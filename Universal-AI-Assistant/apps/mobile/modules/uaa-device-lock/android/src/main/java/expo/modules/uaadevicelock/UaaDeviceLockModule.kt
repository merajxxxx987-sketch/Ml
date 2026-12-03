package expo.modules.uaadevicelock

import android.content.Context
import android.net.Uri
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import expo.modules.kotlin.Promise
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.File
import java.io.FileInputStream
import java.security.MessageDigest
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.security.PublicKey
import java.util.UUID

class UaaDeviceLockModule : Module() {
  companion object {
    private const val KEY_ALIAS = "uaa.owner.device-lock.p256.v1"
    private const val PREFS = "uaa.device-lock.private"
    private const val DEVICE_ID_KEY = "device_id"
  }

  override fun definition() = ModuleDefinition {
    Name("UaaDeviceLock")

    AsyncFunction("getDeviceId") {
      val context = appContext.reactContext ?: throw IllegalStateException("Android context is unavailable.")
      val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
      val existing = prefs.getString(DEVICE_ID_KEY, null)
      if (existing != null && existing.matches(Regex("^[a-f0-9]{32}$"))) {
        existing
      } else {
        val created = UUID.randomUUID().toString().replace("-", "")
        prefs.edit().putString(DEVICE_ID_KEY, created).commit()
        created
      }
    }

    AsyncFunction("createKey") {
      val context = appContext.reactContext ?: throw IllegalStateException("Android context is unavailable.")
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
        throw IllegalStateException("Device-lock signing requires Android 11 or newer.")
      }
      val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
      if (!keyStore.containsAlias(KEY_ALIAS)) {
        val generator = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        val authTypes = KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL
        val spec = KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY)
          .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
          .setDigests(KeyProperties.DIGEST_SHA256)
          .setUserAuthenticationRequired(true)
          .setUserAuthenticationParameters(0, authTypes)
          .build()
        generator.initialize(spec)
        generator.generateKeyPair()
      }
      val publicKey = keyStore.getCertificate(KEY_ALIAS)?.publicKey
        ?: throw IllegalStateException("Device public key could not be loaded.")
      base64Url(publicKey.encoded)
    }

    AsyncFunction("isKeyAvailable") {
      val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
      keyStore.containsAlias(KEY_ALIAS)
    }

    AsyncFunction("sha256File") { uri: String ->
      val context = appContext.reactContext ?: throw IllegalStateException("Android context is unavailable.")
      if (!uri.startsWith("file://") || uri.length > 4096) {
        throw IllegalArgumentException("Model file URI is invalid.")
      }
      val parsedPath = Uri.parse(uri).path ?: throw IllegalArgumentException("Model file path is invalid.")
      val file = File(parsedPath).canonicalFile
      val privateRoot = context.filesDir.canonicalFile.path + File.separator
      if (!file.path.startsWith(privateRoot) || !file.isFile || file.length() <= 0L ||
          file.length() > 2L * 1024L * 1024L * 1024L) {
        throw SecurityException("Only bounded files inside private app storage can be hashed.")
      }
      val digest = MessageDigest.getInstance("SHA-256")
      FileInputStream(file).use { input ->
        val buffer = ByteArray(1024 * 1024)
        while (true) {
          val count = input.read(buffer)
          if (count < 0) break
          digest.update(buffer, 0, count)
        }
      }
      digest.digest().joinToString("") { byte -> "%02x".format(byte) }
    }

    AsyncFunction("sign") { message: String, promise: Promise ->
      if (message.isBlank() || message.length > 2048) {
        promise.reject("E_INVALID_MESSAGE", "Device authentication message is invalid.", null)
        return@AsyncFunction
      }
      val activity = appContext.currentActivity as? FragmentActivity
      if (activity == null) {
        promise.reject("E_NO_ACTIVITY", "Android authentication activity is unavailable.", null)
        return@AsyncFunction
      }
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
        promise.reject("E_UNSUPPORTED_ANDROID", "Fingerprint plus device PIN/pattern authentication requires Android 11 or newer.", null)
        return@AsyncFunction
      }

      try {
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val privateKey = keyStore.getKey(KEY_ALIAS, null) as? PrivateKey
          ?: throw IllegalStateException("Device key is not enrolled.")
        val signature = Signature.getInstance("SHA256withECDSA")
        signature.initSign(privateKey)

        val promptInfo = BiometricPrompt.PromptInfo.Builder()
          .setTitle("Unlock Universal AI Assistant")
          .setSubtitle("Verify with fingerprint or your phone's screen lock")
          .setDescription("Your PIN or pattern stays on this device.")
          .setAllowedAuthenticators(
            BiometricManager.Authenticators.BIOMETRIC_STRONG or
              BiometricManager.Authenticators.DEVICE_CREDENTIAL
          )
          .build()

        val prompt = BiometricPrompt(
          activity,
          ContextCompat.getMainExecutor(activity),
          object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
              try {
                val authorized = result.cryptoObject?.signature
                  ?: throw IllegalStateException("Android did not authorize the signing operation.")
                authorized.update(message.toByteArray(Charsets.UTF_8))
                promise.resolve(base64Url(authorized.sign()))
              } catch (error: Exception) {
                promise.reject("E_DEVICE_SIGNATURE", "Device signature could not be created.", error)
              }
            }

            override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
              promise.reject("E_DEVICE_AUTH_CANCELLED", "Device verification was cancelled or unavailable.", null)
            }

            override fun onAuthenticationFailed() {
              // Android owns retry and lockout behavior; do not inspect or store credential input.
            }
          }
        )
        prompt.authenticate(promptInfo, BiometricPrompt.CryptoObject(signature))
      } catch (error: Exception) {
        promise.reject("E_DEVICE_AUTH", "Device authentication could not start.", error)
      }
    }
  }

  private fun base64Url(value: ByteArray): String =
    android.util.Base64.encodeToString(value, android.util.Base64.URL_SAFE or android.util.Base64.NO_WRAP or android.util.Base64.NO_PADDING)
}
