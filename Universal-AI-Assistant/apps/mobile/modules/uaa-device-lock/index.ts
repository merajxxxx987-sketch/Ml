import { requireNativeModule } from "expo-modules-core";

type UaaDeviceLockNative = {
  getDeviceId(): Promise<string>;
  createKey(): Promise<string>;
  sign(message: string): Promise<string>;
  isKeyAvailable(): Promise<boolean>;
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
