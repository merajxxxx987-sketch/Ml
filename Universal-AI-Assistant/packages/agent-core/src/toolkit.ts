/**
 * Curated tool catalog for the Universal AI Assistant.
 * This is metadata only: availability must be probed by a trusted backend runner.
 * Never execute install commands from this mobile bundle.
 */
export type ToolCategory = "android-build" | "reverse-engineering" | "device-debug" | "security" | "general-dev";
export type ToolRisk = "read-only" | "build-write" | "device-control" | "security-scan";
export interface ToolDefinition {
  id: string;
  name: string;
  category: ToolCategory;
  purpose: string;
  executable: string;
  installHint: string;
  risk: ToolRisk;
  requiresSandbox: true;
  requiresConnectedDevice?: boolean;
  supportedHosts: Array<"linux" | "windows" | "macos">;
}
export type ToolAvailability = "unknown" | "available" | "missing" | "unsupported" | "error";
export interface ToolProbeResult { toolId: string; availability: ToolAvailability; version?: string; detail?: string; checkedAt: string; }

/** Tools are installed on the isolated backend worker, never inside the Android APK. */
export const TOOL_CATALOG: readonly ToolDefinition[] = [
  {id:"jadx",name:"JADX",category:"reverse-engineering",purpose:"Decompile DEX bytecode into readable Java-like source for authorized APK analysis.",executable:"jadx",installHint:"Download the official JADX release and verify its checksum.",risk:"read-only",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"apktool",name:"APKTool",category:"reverse-engineering",purpose:"Decode APK resources, manifest and Smali; rebuild only authorized test packages.",executable:"apktool",installHint:"Install the official APKTool wrapper and JAR.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"android-sdk",name:"Android SDK Command-line Tools",category:"android-build",purpose:"Manage Android SDK platforms and build tools.",executable:"sdkmanager",installHint:"Install Android command-line tools from the official Android developer site.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"gradle",name:"Gradle",category:"android-build",purpose:"Build and test Android projects using their checked-in Gradle Wrapper where possible.",executable:"gradle",installHint:"Prefer the project's Gradle Wrapper; install a pinned Gradle only when needed.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"adb",name:"Android Platform Tools (ADB)",category:"device-debug",purpose:"Install/debug authorized builds and collect device diagnostics.",executable:"adb",installHint:"Install Android SDK Platform Tools.",risk:"device-control",requiresSandbox:true,requiresConnectedDevice:true,supportedHosts:["linux","windows","macos"]},
  {id:"logcat",name:"Android Logcat",category:"device-debug",purpose:"Read Android system and application logs from an authorized connected device or emulator.",executable:"adb",installHint:"Included with Android Platform Tools; use adb logcat.",risk:"read-only",requiresSandbox:true,requiresConnectedDevice:true,supportedHosts:["linux","windows","macos"]},
  {id:"mobsf",name:"MobSF",category:"security",purpose:"Run static and, when a dedicated emulator is provisioned, dynamic mobile application security analysis.",executable:"mobsf",installHint:"Deploy the official MobSF container on a dedicated isolated host.",risk:"security-scan",requiresSandbox:true,supportedHosts:["linux"]},
  {id:"semgrep",name:"Semgrep",category:"security",purpose:"Scan source code for security and correctness patterns.",executable:"semgrep",installHint:"Install Semgrep in the isolated worker and pin its version.",risk:"read-only",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"gitleaks",name:"Gitleaks",category:"security",purpose:"Detect accidentally committed secrets without printing secret values into logs.",executable:"gitleaks",installHint:"Install the official Gitleaks release.",risk:"read-only",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"trivy",name:"Trivy",category:"security",purpose:"Scan dependencies, container images and filesystem vulnerabilities.",executable:"trivy",installHint:"Install the official Trivy CLI and update its database in a controlled job.",risk:"security-scan",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"git",name:"Git",category:"general-dev",purpose:"Inspect and manage authorized repository worktrees and branches.",executable:"git",installHint:"Install Git on the worker image.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"python",name:"Python",category:"general-dev",purpose:"Run project scripts and test suites inside isolated workspaces.",executable:"python3",installHint:"Install a supported Python runtime and create per-job virtual environments.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"node",name:"Node.js",category:"general-dev",purpose:"Run JavaScript/TypeScript tooling, Expo and web project tests.",executable:"node",installHint:"Install an LTS Node.js runtime and use lockfile-pinned dependencies.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"java",name:"JDK",category:"android-build",purpose:"Compile and test Java/Kotlin Android projects.",executable:"java",installHint:"Install a supported LTS JDK matching the project's Android Gradle Plugin.",risk:"build-write",requiresSandbox:true,supportedHosts:["linux","windows","macos"]},
  {id:"maestro",name:"Maestro",category:"device-debug",purpose:"Automate UI smoke tests on an authorized emulator or device.",executable:"maestro",installHint:"Install Maestro on a worker with an isolated Android emulator.",risk:"device-control",requiresSandbox:true,requiresConnectedDevice:true,supportedHosts:["linux","macos"]}
] as const;

export const TOOL_CATEGORIES: ReadonlyArray<{id:ToolCategory;label:string}> = [
  {id:"android-build",label:"Android build"},
  {id:"reverse-engineering",label:"Reverse engineering"},
  {id:"device-debug",label:"Device testing & logs"},
  {id:"security",label:"Security analysis"},
  {id:"general-dev",label:"Development basics"}
];

export function getToolDefinition(id:string):ToolDefinition|undefined {
  return TOOL_CATALOG.find(tool=>tool.id===id);
}
export function validateToolProbe(result:ToolProbeResult):boolean {
  return !!result && !!getToolDefinition(result.toolId) &&
    ["unknown","available","missing","unsupported","error"].includes(result.availability) &&
    typeof result.checkedAt==="string";
}
