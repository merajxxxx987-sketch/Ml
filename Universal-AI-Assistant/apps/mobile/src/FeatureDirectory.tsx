import React, { useMemo, useState } from "react";
import { Text, TextInput, TouchableOpacity, View } from "react-native";

type Tab = "home" | "team" | "tasks" | "projects" | "personal" | "admin" | "tools";
type Feature = { id: string; title: string; description: string; tab: Tab; category: "AI" | "WORK" | "TOOLS"; icon: string; keywords: string };

const FEATURES: Feature[] = [
  { id:"team", title:"AI Team", description:"Run Atlas and the specialist agents together on a goal.", tab:"team", category:"AI", icon:"✦", keywords:"agents atlas team coordinator research engineering chat" },
  { id:"personal", title:"My Offline AI", description:"Chat with a model running locally on this phone.", tab:"personal", category:"AI", icon:"◉", keywords:"local model offline personal ai llama memory" },
  { id:"agents", title:"Agent Directory", description:"See each agent’s role, skills and responsibilities.", tab:"team", category:"AI", icon:"◎", keywords:"specialists roles responsibilities" },
  { id:"tasks", title:"Task Manager", description:"Create tasks, check progress and run queued work.", tab:"tasks", category:"WORK", icon:"☷", keywords:"queue priority admin task progress" },
  { id:"projects", title:"Project Workspace", description:"Create projects and inspect files or review proposed edits.", tab:"projects", category:"WORK", icon:"▣", keywords:"source files templates workspace code" },
  { id:"admin", title:"Owner & Admin", description:"Manage the private session, security and worker activity.", tab:"admin", category:"WORK", icon:"⌑", keywords:"unlock fingerprint security owner audit" },
  { id:"github", title:"GitHub & Builds", description:"Check repository connection, review changes and request APK builds.", tab:"tools", category:"TOOLS", icon:"⌘", keywords:"git github repository actions build apk commit proposal" },
  { id:"developer", title:"Developer Tools", description:"Find APK, Android, reverse-engineering and security tools.", tab:"tools", category:"TOOLS", icon:"⌘", keywords:"jadx apktool adb gradle logcat mobsf semgrep gitleaks trivy" },
  { id:"git", title:"Git", description:"Work with repository history, branches and source changes in a controlled workspace.", tab:"tools", category:"TOOLS", icon:"⑂", keywords:"git commit branch diff log clone repository" },
  { id:"github-tools", title:"GitHub", description:"Check the connected repository, inspect proposed changes and review build status.", tab:"tools", category:"TOOLS", icon:"⌘", keywords:"github pull request actions repo build workflow" },
  { id:"jadx", title:"JADX", description:"Inspect authorized APKs by converting DEX bytecode into readable source.", tab:"admin", category:"TOOLS", icon:"⌕", keywords:"apk decompile reverse engineering java dex" },
  { id:"apktool", title:"APKTool", description:"Decode APK resources, manifest and Smali for authorized analysis.", tab:"admin", category:"TOOLS", icon:"▣", keywords:"apk manifest resources smali decode" },
  { id:"android-build", title:"Android SDK & Gradle", description:"Prepare, compile and package Android projects.", tab:"tools", category:"TOOLS", icon:"⚙", keywords:"android sdk gradle build compile apk" },
  { id:"device-debug", title:"ADB & Logcat", description:"Inspect app logs and troubleshoot a connected Android device or emulator.", tab:"tools", category:"TOOLS", icon:"⌁", keywords:"adb logcat device debug emulator" },
  { id:"security", title:"Security Scanners", description:"Check source and APK artifacts with Semgrep, Gitleaks, Trivy and MobSF.", tab:"admin", category:"TOOLS", icon:"◇", keywords:"semgrep gitleaks trivy mobsf security scan vulnerability" },
  { id:"artifacts", title:"APK & File Scanner", description:"Upload an APK or source ZIP, scan it and inspect approved files.", tab:"admin", category:"TOOLS", icon:"▤", keywords:"artifact upload scan quarantine apk zip" },
  { id:"memory", title:"Private Memory", description:"Save, search and export notes for your personal AI.", tab:"personal", category:"AI", icon:"♡", keywords:"memory notes knowledge save export" }
];

const FILTERS = ["ALL", "AI", "WORK", "TOOLS"] as const;

function FeatureDirectory({ onNavigate, language }: { onNavigate: (tab: Tab) => void; language: "bn" | "en" }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("ALL");
  const bn: Record<string,string> = { "Find a feature":"ফিচার খুঁজে নাও","Search what you want to do. Each card explains its purpose and opens the right section.":"তুমি কী করতে চাও লিখে খুঁজো। প্রতিটি কার্ডে কাজের বিবরণ আছে; চাপলে সরাসরি সেই বিভাগ খুলবে।","Search: GitHub, APK, agents, memory…":"খুঁজো: GitHub, APK, Agent, Memory…","No matching feature. Try another word.":"মিল পাওয়া যায়নি। অন্য শব্দ দিয়ে খুঁজে দেখো।","OPEN SECTION":"বিভাগ খুলুন","ALL":"সব","AI":"এআই","WORK":"কাজ","TOOLS":"টুলস" };
  const label = (value: string) => language === "bn" ? (bn[value] ?? value) : value;
  const bnFeatures: Record<string,{title:string;description:string}> = {
    team:{title:"AI টিম",description:"Atlas ও বিশেষজ্ঞ Agent-দের দিয়ে একসাথে একটি লক্ষ্য সম্পন্ন করো।"},
    personal:{title:"আমার অফলাইন AI",description:"এই ফোনে চলা Local Model-এর সঙ্গে চ্যাট করো।"},
    agents:{title:"Agent পরিচিতি",description:"প্রতিটি Agent-এর দায়িত্ব, দক্ষতা ও কাজ দেখো।"},
    tasks:{title:"কাজের তালিকা",description:"কাজ তৈরি করো, অগ্রগতি দেখো এবং অপেক্ষমাণ কাজ চালাও।"},
    projects:{title:"প্রজেক্ট ওয়ার্কস্পেস",description:"প্রজেক্ট তৈরি করো, ফাইল দেখো এবং প্রস্তাবিত পরিবর্তন যাচাই করো।"},
    admin:{title:"মালিক ও নিরাপত্তা",description:"Private Session, নিরাপত্তা ও Worker কার্যক্রম পরিচালনা করো।"},
    github:{title:"GitHub ও বিল্ড",description:"Repository সংযোগ, পরিবর্তনের প্রস্তাব ও APK Build-এর অবস্থা দেখো।"},
    developer:{title:"ডেভেলপার টুলস",description:"APK, Android, Reverse Engineering ও Security টুল খুঁজে নাও।"},
    git:{title:"Git",description:"নিয়ন্ত্রিত Workspace-এ Repository History, Branch ও Source পরিবর্তন দেখো।"},
    "github-tools":{title:"GitHub",description:"সংযুক্ত Repository, পরিবর্তনের প্রস্তাব ও Build-এর অবস্থা যাচাই করো।"},
    jadx:{title:"JADX",description:"অনুমোদিত APK-এর DEX Bytecode থেকে পড়ার উপযোগী Source দেখো।"},
    apktool:{title:"APKTool",description:"অনুমোদিত বিশ্লেষণের জন্য APK Resource, Manifest ও Smali Decode করো।"},
    "android-build":{title:"Android SDK ও Gradle",description:"Android Project প্রস্তুত, Compile ও APK Package করো।"},
    "device-debug":{title:"ADB ও Logcat",description:"Android Device বা Emulator-এর Log দেখে সমস্যা খুঁজে বের করো।"},
    security:{title:"Security Scanner",description:"Semgrep, Gitleaks, Trivy ও MobSF দিয়ে Source এবং APK পরীক্ষা করো।"},
    artifacts:{title:"APK ও ফাইল স্ক্যান",description:"APK বা Source ZIP আপলোড, স্ক্যান ও অনুমোদিত ফাইল পরীক্ষা করো।"},
    memory:{title:"ব্যক্তিগত Memory",description:"Personal AI-এর জন্য নোট সংরক্ষণ, খোঁজা ও Export করো।"}
  };
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return FEATURES.filter(item =>
      (filter === "ALL" || item.category === filter) &&
      (!q || (item.title + " " + item.description + " " + item.keywords + " " + (bnFeatures[item.id]?.title ?? "") + " " + (bnFeatures[item.id]?.description ?? "")).toLowerCase().includes(q))
    );
  }, [query, filter, language]);

  return <View style={{ marginTop:18 }}>
    <Text style={{ color:"#f3f6ff", fontSize:20, fontWeight:"900" }}>{label("Find a feature")}</Text>
    <Text style={{ color:"#91a0bd", fontSize:11, lineHeight:18, marginTop:5, marginBottom:10 }}>
      {label("Search what you want to do. Each card explains its purpose and opens the right section.")}
    </Text>
    <TextInput
      value={query}
      onChangeText={setQuery}
      placeholder={label("Search: GitHub, APK, agents, memory…")}
      placeholderTextColor="#71809d"
      returnKeyType="search"
      style={{ minHeight:48, backgroundColor:"#111a2d", borderWidth:1, borderColor:"#344766", borderRadius:13, paddingHorizontal:14, color:"#fff", fontSize:13 }}
      accessibilityLabel="Search app features"
    />
    <View style={{ flexDirection:"row", flexWrap:"wrap", gap:7, marginTop:10, marginBottom:5 }}>
      {FILTERS.map(item => <TouchableOpacity key={item} onPress={() => setFilter(item)} accessibilityRole="button" accessibilityState={{ selected:filter===item }}
        style={{ paddingHorizontal:13, paddingVertical:8, borderRadius:18, backgroundColor:filter===item?"#8ba6ed":"#1a2942", borderWidth:1, borderColor:filter===item?"#a9bfff":"#2c3c58" }}>
        <Text style={{ color:filter===item?"#10182b":"#b8c6df", fontSize:10, fontWeight:"900" }}>{label(item)}</Text>
      </TouchableOpacity>)}
    </View>
    <View style={{ gap:8, marginTop:4 }}>
      {visible.map(item => { const localized = language === "bn" ? bnFeatures[item.id] : undefined; return <TouchableOpacity key={item.id} onPress={() => onNavigate(item.tab)} accessibilityRole="button"
        style={{ width:"100%", minHeight:82, paddingHorizontal:12, paddingVertical:11, borderRadius:14, borderWidth:1, borderColor:"#2a3b5b", backgroundColor:"#141f35", flexDirection:"row", alignItems:"center", gap:11 }}>
        <View style={{ width:38, height:38, flexShrink:0, borderRadius:12, alignItems:"center", justifyContent:"center", backgroundColor:"#263b61" }}>
          <Text style={{ color:"#b9d0ff", fontSize:19, fontWeight:"900" }}>{item.icon}</Text>
        </View>
        <View style={{ flex:1, minWidth:0 }}>
          <View style={{ flexDirection:"row", alignItems:"center", flexWrap:"wrap", gap:6 }}>
            <Text style={{ color:"#f0f4ff", fontSize:13, fontWeight:"900", flexShrink:1 }}>{localized?.title ?? item.title}</Text>
            <Text style={{ color:"#8296bd", fontSize:8, fontWeight:"900" }}>{label(item.category)}</Text>
          </View>
          <Text numberOfLines={2} style={{ color:"#9cabc7", fontSize:10, lineHeight:15, marginTop:4 }}>{localized?.description ?? item.description}</Text>
        </View>
        <Text style={{ color:"#a9c0ff", fontSize:17, fontWeight:"900" }}>›</Text>
      </TouchableOpacity>; })}
    </View>
    {visible.length===0 ? <Text style={{ color:"#aab7d1", fontSize:12, paddingVertical:20 }}>{label("No matching feature. Try another word.")}</Text> : null}
  </View>;
}

export default React.memo(FeatureDirectory);
