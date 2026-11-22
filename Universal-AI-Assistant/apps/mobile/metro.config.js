const { getDefaultConfig } = require("expo/metro-config");

// Expo SDK 54 detects npm workspaces and configures monorepo resolution automatically.
module.exports = getDefaultConfig(__dirname);
