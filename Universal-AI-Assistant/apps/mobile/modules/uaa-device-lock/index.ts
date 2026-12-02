import { requireNativeModule } from "expo-modules-core";

type UaaDeviceLockNative = {
  getDeviceId(): Promise<string>;
  createKey(): Promise<string>;
  sign(message: string): Promise<string>;
  isKeyAvailable(): Promise<boolean>;
  sha256File(uri: string): Promise<string>;
};

const Native = requireNativeModule<UaaDeviceLockNative>("UaaDeviceLock");

export function getDeviceId(): Promise<string> {
  return Native.getDeviceId();
}

export function createDevicePublicKey(): Promise<string> {
  return Native.createKey();
}

export function signWithDeviceLock(message: string): Promise<string> {
  if (typeof message !== "string" || !message || message.length > 2048) {
    throw new Error("Device authentication message is invalid.");
  }
  return Native.sign(message);
}

export function isDeviceKeyAvailable(): Promise<boolean> {
  return Native.isKeyAvailable();
}

/** Stream a SHA-256 digest from a bounded file inside Android private app storage. */
export function sha256PrivateFile(uri: string): Promise<string> {
  if (typeof uri !== "string" || !uri.startsWith("file://") || uri.length > 4096) {
    throw new Error("Private model file URI is invalid.");
  }
  return Native.sha256File(uri);
}
