import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Animated, ScrollView, Text, TextInput, TouchableOpacity, View } from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as FileSystem from "expo-file-system/legacy";
import { initLlama, loadLlamaModelInfo } from "llama.rn";
import { sha256PrivateFile } from "../modules/uaa-device-lock";
import { LOCAL_MODEL_SHA256, type LocalModelId, matchesPinnedLocalModelSha256 } from "./local-model-integrity";
import { formatLocalKnowledgeContext } from "./local-knowledge-context";
import { AGENTS, type AgentId } from "@uaa/agent-core/team";
import { buildLocalAgentSystemPrompt } from "@uaa/agent-core/local-agent-prompts";
import { buildLocalTeamPlan, buildLocalStageInput } from "@uaa/agent-core/local-team-coordinator";
import { resolveExecutionBackend } from "@uaa/agent-core/execution-mode";

type ModelId = LocalModelId;
type ChatMessage = { role: "user" | "assistant"; content: string };
type LocalAIProps = { knowledge?: string[] };
type ModelOption = {
  id: ModelId;
  name: string;
  size: string;
  minimumBytes: number;
  filename: string;
  url: string;
  description: string;
  sha256: string;
};
const MODEL_KEY = "universal-ai-assistant.local-model.v1";
const CHAT_KEY = "universal-ai-assistant.local-chat.v1";
const MAX_MODEL_BYTES = 2 * 1024 * 1024 * 1024;
const STOP_WORDS = ["</s>", "<|end|>", "<|eot_id|>", "<|end_of_text|>", "<|im_end|>", "<|endoftext|>"];
const MODELS: ModelOption[] = [
  {
    id: "qwen3-1.7b-q4",
    name: "Qwen3 1.7B · Q4_K_M",
    size: "প্রায় 1.28 GB",
    minimumBytes: 1_250_000_000,
    filename: "Qwen3-1.7B-Q4_K_M.gguf",
    url: "https://huggingface.co/ggml-org/Qwen3-1.7B-GGUF/resolve/daeb8e2/Qwen3-1.7B-Q4_K_M.gguf",
    description: "বেশি সক্ষম Quality Mode; কম ক্ষমতার ফোনে ধীর হতে পারে।",
    sha256: LOCAL_MODEL_SHA256["qwen3-1.7b-q4"],
  },
  {
    id: "qwen3-0.6b-q4",
    name: "Qwen3 0.6B · Q4_K_M",
    size: "প্রায় 0.48 GB",
    minimumBytes: 390_000_000,
    filename: "Qwen3-0.6B-Q4_K_M.gguf",
    url: "https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/f2d6f9c/Qwen3-0.6B-Q4_K_M.gguf",
    description: "লো-এন্ড ফোনের জন্য Smooth Mode; বড় মডেলের তুলনায় কম সক্ষম।",
    sha256: LOCAL_MODEL_SHA256["qwen3-0.6b-q4"],
  },
];

export default function LocalAI({ knowledge = [] }: LocalAIProps) {
  const [selected, setSelected] = useState<ModelId>("qwen3-0.6b-q4");
  const [selectedAgent, setSelectedAgent] = useState<AgentId>("mira");
  const [downloaded, setDownloaded] = useState<Partial<Record<ModelId, string>>>({});
  const [modelIndexReady, setModelIndexReady] = useState(false);
  const [modelIndexWritable, setModelIndexWritable] = useState(false);
  const [progress, setProgress] = useState(0);
  const [busy, setBusy] = useState<"download" | "load" | "chat" | null>(null);
  const [loadedModel, setLoadedModel] = useState<ModelId | null>(null);
  const [status, setStatus] = useState("মডেল ডাউনলোড করা হয়নি।");
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatReady, setChatReady] = useState(false);
  const contextRef = useRef<Awaited<ReturnType<typeof initLlama>> | null>(null);
  const mountedRef = useRef(true);
  const pulse = useRef(new Animated.Value(0.88)).current;

  useEffect(() => {
    const animation = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 1, duration: 1800, useNativeDriver: true }),
      Animated.timing(pulse, { toValue: 0.88, duration: 1800, useNativeDriver: true }),
    ]));
    animation.start();
    return () => animation.stop();
  }, [pulse]);

  useEffect(() => {
    mountedRef.current = true;
    AsyncStorage.getItem(MODEL_KEY).then(raw => {
      if (!raw) { setModelIndexReady(true); setModelIndexWritable(true); return; }
      const parsed: unknown = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("Invalid local model index.");
      const safe: Partial<Record<ModelId, string>> = {};
      for (const model of MODELS) {
        const path = (parsed as Record<string, unknown>)[model.id];
        if (typeof path === "string" && path.startsWith("file://")) safe[model.id] = path;
      }
      if (mountedRef.current) { setDownloaded(safe); setModelIndexReady(true); setModelIndexWritable(true); }
    }).catch(() => setStatus("আগের মডেল তালিকা পড়া যায়নি; ফাইল মুছে ফেলা হয়নি।"));
    AsyncStorage.getItem(CHAT_KEY).then(raw => {
      if (!raw) { setChatReady(true); return; }
      const parsed: unknown = JSON.parse(raw);
      if (!Array.isArray(parsed)) throw new Error("Invalid local chat history.");
      const valid = parsed.filter((item): item is ChatMessage => !!item && typeof item === "object" &&
        ((item as ChatMessage).role === "user" || (item as ChatMessage).role === "assistant") &&
        typeof (item as ChatMessage).content === "string" && (item as ChatMessage).content.length <= 6000);
      if (mountedRef.current) { setMessages(valid.slice(-30)); setChatReady(true); }
    }).catch(() => { if (mountedRef.current) setStatus("আগের offline chat পড়া যায়নি; সংরক্ষিত তথ্য মুছে ফেলা হয়নি."); });
    return () => {
      mountedRef.current = false;
      const context = contextRef.current;
      contextRef.current = null;
      if (context) void context.release().catch(() => undefined);
    };
  }, []);

  useEffect(() => {
    if (!modelIndexReady || !modelIndexWritable) return;
    void AsyncStorage.setItem(MODEL_KEY, JSON.stringify(downloaded)).catch(() => {
      setStatus("মডেলটি আছে, কিন্তু তার local index সংরক্ষণ করা যায়নি।");
    });
  }, [downloaded, modelIndexReady, modelIndexWritable]);

  useEffect(() => {
    if (!chatReady) return;
    void AsyncStorage.setItem(CHAT_KEY, JSON.stringify(messages.slice(-30))).catch(() => setStatus("Offline chat সংরক্ষণ করা যায়নি।"));
  }, [messages, chatReady]);

  const model = MODELS.find(item => item.id === selected) ?? MODELS[0];
  const modelPath = downloaded[selected];

  // Local-first release currently runs in explicit local_only mode. No cloud
  // fallback is possible until a future UI consent flow and provider exist.
  function getLocalExecutionDecision() {
    return resolveExecutionBackend({
      mode: "local_only",
      localRuntimeAvailable: contextRef.current !== null,
      cloudConsentEnabled: false,
      cloudProviderConfigured: false,
      cloudReachable: false,
    });
  }

  async function downloadSelectedModel() {
    if (busy) return;
    const directory = FileSystem.documentDirectory;
    if (!directory) {
      setStatus("এই ডিভাইসে private app storage পাওয়া যায়নি।");
      return;
    }
    setBusy("download");
    setProgress(0);
    setStatus("মডেল ডাউনলোড হচ্ছে… অ্যাপ বন্ধ না করে অপেক্ষা করো।");
    const destination = directory + model.filename;
    const partialDestination = destination + ".partial";
    try {
      // Never download directly over the final model path. A process death or
      // network interruption must leave only a disposable partial file.
      await FileSystem.deleteAsync(partialDestination, { idempotent: true });
      const existing = await FileSystem.getInfoAsync(destination);
      if (existing.exists && typeof existing.size === "number" && existing.size >= model.minimumBytes && existing.size <= MAX_MODEL_BYTES) {
        try {
          const digest = await sha256PrivateFile(destination);
          if (!matchesPinnedLocalModelSha256(model.id, digest)) throw new Error("SHA-256 mismatch");
          await loadLlamaModelInfo(destination);
          setDownloaded(current => ({ ...current, [selected]: destination }));
          setStatus("আগের মডেল ফাইলের SHA-256 ও GGUF যাচাই সফল হয়েছে।");
          return;
        } catch {
          await FileSystem.deleteAsync(destination, { idempotent: true });
          setDownloaded(current => { const next = { ...current }; delete next[selected]; return next; });
          setStatus("আগের মডেল ফাইলের SHA-256/GGUF যাচাই ব্যর্থ; নিরাপদে মুছে নতুন করে ডাউনলোড হচ্ছে।");
        }
      }
      if (existing.exists) {
        await FileSystem.deleteAsync(destination, { idempotent: true });
        setDownloaded(current => { const next = { ...current }; delete next[selected]; return next; });
      }
      const task = FileSystem.createDownloadResumable(
        model.url,
        partialDestination,
        {},
        report => {
          if (report.totalBytesExpectedToWrite > 0) {
            setProgress(Math.min(100, Math.floor(report.totalBytesWritten / report.totalBytesExpectedToWrite * 100)));
          }
        },
      );
      const result = await task.downloadAsync();
      if (!result?.uri) throw new Error("ডাউনলোড সম্পূর্ণ হয়নি।");
      const info = await FileSystem.getInfoAsync(result.uri);
      if (!info.exists || typeof info.size !== "number" || info.size < model.minimumBytes || info.size > MAX_MODEL_BYTES) {
        await FileSystem.deleteAsync(result.uri, { idempotent: true });
        setDownloaded(current => { const next = { ...current }; delete next[selected]; return next; });
        throw new Error("মডেল ফাইলের আকার সঠিক নয়; অসম্পূর্ণ ফাইল মুছে দেওয়া হয়েছে।");
      }
      const digest = await sha256PrivateFile(result.uri);
      if (!matchesPinnedLocalModelSha256(model.id, digest)) {
        await FileSystem.deleteAsync(result.uri, { idempotent: true });
        setDownloaded(current => { const next = { ...current }; delete next[selected]; return next; });
        throw new Error("ডাউনলোড করা মডেলের SHA-256 মিলেনি; ফাইল মুছে দেওয়া হয়েছে।");
      }
      await loadLlamaModelInfo(result.uri);
      // Promote only after size, digest and GGUF validation all succeed.
      // The temporary and final files share app-private storage.
      await FileSystem.deleteAsync(destination, { idempotent: true });
      await FileSystem.moveAsync({ from: result.uri, to: destination });
      setDownloaded(current => ({ ...current, [selected]: destination }));
      setProgress(100);
      setStatus("মডেল ডাউনলোড সম্পূর্ণ। এখন Load Model চাপো।");
    } catch (error) {
      // A failed transfer or validation must never be mistaken for a usable model.
      await FileSystem.deleteAsync(partialDestination, { idempotent: true }).catch(() => undefined);
      setStatus(error instanceof Error ? error.message : "মডেল ডাউনলোড ব্যর্থ হয়েছে।");
    } finally {
      setBusy(null);
    }
  }

  async function loadSelectedModel() {
    if (busy || !modelPath) return;
    setBusy("load");
    setStatus("মডেল RAM-এ লোড হচ্ছে… প্রথমবার কিছুটা সময় লাগতে পারে।");
    try {
      if (contextRef.current) {
        await contextRef.current.release();
        contextRef.current = null;
        setLoadedModel(null);
      }
      const info = await FileSystem.getInfoAsync(modelPath);
      if (!info.exists || typeof info.size !== "number" || info.size < model.minimumBytes || info.size > MAX_MODEL_BYTES) {
        throw new Error("মডেল ফাইলের আকার যাচাই ব্যর্থ হয়েছে।");
      }
      const digest = await sha256PrivateFile(modelPath);
      if (digest !== model.sha256) {
        await FileSystem.deleteAsync(modelPath, { idempotent: true });
        setDownloaded(current => { const next = { ...current }; delete next[selected]; return next; });
        throw new Error("মডেলের SHA-256 মিলেনি; পরিবর্তিত ফাইল মুছে দেওয়া হয়েছে।");
      }
      await loadLlamaModelInfo(modelPath);
      const context = await initLlama({
        model: modelPath,
        n_ctx: 2048,
        n_batch: 64,
        n_threads: 4,
        n_gpu_layers: 0,
        use_mlock: false,
      });
      contextRef.current = context;
      setLoadedModel(selected);
      setStatus("Local AI প্রস্তুত। এখন ইন্টারনেট ছাড়াই চ্যাট করতে পারবে।");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "মডেল লোড করা যায়নি।");
    } finally {
      setBusy(null);
    }
  }

  async function unloadModel() {
    if (busy || !contextRef.current) return;
    setBusy("load");
    try {
      await contextRef.current.release();
      contextRef.current = null;
      setLoadedModel(null);
      setStatus("মডেল RAM থেকে unload করা হয়েছে; স্টোরেজের ফাইল থাকবে।");
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "মডেল unload করা যায়নি।");
    } finally {
      setBusy(null);
    }
  }

  async function completeForAgent(agentId: AgentId, content: string): Promise<string> {
    const context = contextRef.current;
    if (!context) throw new Error("Local model unloaded during team run.");
    const result = await context.completion({
      messages: [
        { role: "system", content: buildLocalAgentSystemPrompt(agentId, formatLocalKnowledgeContext(knowledge)) },
        { role: "user", content: content + " /no_think" }
      ],
      n_predict: 112, temperature: 0.55, top_p: 0.8, top_k: 20, stop: STOP_WORDS
    });
    return (result.text || "").trim().slice(0, 1600);
  }

  async function sendMessage() {
    const prompt = input.trim();
    const context = contextRef.current;
    if (!prompt || !context || busy) return;
    const decision = getLocalExecutionDecision();
    if (decision.backend !== "local") { setStatus("Local runtime unavailable; cloud use is disabled."); return; }
    const next = [...messages, { role: "user" as const, content: prompt }];
    setMessages([...next, { role: "assistant", content: "" }]);
    setInput("");
    setBusy("chat");
    setStatus("ফোনেই উত্তর তৈরি হচ্ছে…");
    try {
      const result = await context.completion(
        {
          messages: [
            { role: "system", content: buildLocalAgentSystemPrompt(selectedAgent, formatLocalKnowledgeContext(knowledge)) },
            ...next.slice(-8).map((message, index, list) => message.role === "user" && index === list.length - 1 ? { ...message, content: message.content + " /no_think" } : message),
          ],
          n_predict: 160, temperature: 0.7, top_p: 0.8, top_k: 20, stop: STOP_WORDS,
        },
        data => {
          if (data.token) setMessages(current => {
            const copy = [...current]; const last = copy[copy.length - 1];
            if (last?.role === "assistant") copy[copy.length - 1] = { ...last, content: last.content + data.token };
            return copy;
          });
        },
      );
      setMessages(current => {
        const copy = [...current]; const last = copy[copy.length - 1];
        if (last?.role === "assistant" && !last.content) copy[copy.length - 1] = { ...last, content: result.text || "উত্তর তৈরি হয়নি।" };
        return copy;
      });
      setStatus("সম্পূর্ণ offline inference · " + model.name);
    } catch (error) {
      setMessages(current => {
        const copy = [...current]; const last = copy[copy.length - 1];
        if (last?.role === "assistant") copy[copy.length - 1] = { ...last, content: "ত্রুটি: " + (error instanceof Error ? error.message : "Local inference ব্যর্থ হয়েছে।") };
        return copy;
      });
      setStatus("Local AI উত্তর তৈরি করতে পারেনি।");
    } finally { setBusy(null); }
  }

  async function runLocalTeam() {
    const task = input.trim();
    if (!task || !contextRef.current || busy) return;
    const decision = getLocalExecutionDecision();
    if (decision.backend !== "local") { setStatus("Local runtime unavailable; cloud use is disabled."); return; }
    const plan = buildLocalTeamPlan(selectedAgent);
    setInput("");
    setBusy("chat");
    setStatus("Atlas ও Specialist team ধাপে ধাপে কাজ করছে…");
    setMessages(current => [...current, { role: "user", content: "TEAM TASK: " + task }, { role: "assistant", content: "টিম কাজ শুরু করেছে…\n" }]);
    const outputs: string[] = [];
    try {
      for (let index = 0; index < plan.length; index += 1) {
        if (!mountedRef.current || !contextRef.current) throw new Error("Team run stopped because the screen or model was closed.");
        const stage = plan[index];
        setStatus((index + 1) + "/4 · " + (AGENTS.find(agent => agent.id === stage.agentId)?.name ?? stage.agentId) + " কাজ করছে…");
        const answer = await completeForAgent(stage.agentId, buildLocalStageInput(task, stage.purpose, outputs.join("\n\n")));
        outputs.push((AGENTS.find(agent => agent.id === stage.agentId)?.name ?? stage.agentId) + ": " + (answer || "কোনো উত্তর তৈরি হয়নি।"));
        setMessages(current => {
          const copy = [...current]; const last = copy[copy.length - 1];
          if (last?.role === "assistant") copy[copy.length - 1] = { ...last, content: outputs.join("\n\n") };
          return copy;
        });
      }
      setStatus("৪ ধাপের local team run সম্পূর্ণ · একই on-device model");
    } catch (error) {
      setStatus("Team run থেমেছে: " + (error instanceof Error ? error.message : "অজানা ত্রুটি"));
    } finally { setBusy(null); }
  }

  function clearConversation() {
    setMessages([]);
    setStatus("Offline chat history cleared from this phone.");
  }

  async function removeSelectedModel() {
    if (busy) return;
    if (loadedModel === selected) {
      await unloadModel();
      if (contextRef.current) return;
    }
    const path = downloaded[selected];
    if (path) await FileSystem.deleteAsync(path, { idempotent: true }).catch(() => undefined);
    setDownloaded(current => {
      const next = { ...current };
      delete next[selected];
      return next;
    });
    setMessages([]);
    setStatus("মডেল ফাইল এই ফোন থেকে মুছে ফেলা হয়েছে।");
  }

  return (
    <View style={{ backgroundColor: "#111a2d", borderColor: "#30415f", borderWidth: 1, borderRadius: 16, padding: 15, marginTop: 14, elevation: 5, shadowColor: "#000", shadowOpacity: 0.2, shadowRadius: 12, shadowOffset: { width: 0, height: 6 } }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <Animated.View style={{ width: 8, height: 8, borderRadius: 5, backgroundColor: "#91aaff", opacity: pulse, transform: [{ scale: pulse }] }} />
        <Text style={{ color: "#91a8e8", fontSize: 10, fontWeight: "900", letterSpacing: 1.2 }}>ON-DEVICE INFERENCE · llama.cpp</Text>
      </View>
      <Text style={{ color: "#f3f5ff", fontSize: 18, fontWeight: "800", marginTop: 7 }}>তোমার Local AI</Text>
      <Text style={{ color: "#91a8e8", fontSize: 10, fontWeight: "900", marginTop: 14 }}>LOCAL SPECIALIST · {AGENTS.find(agent => agent.id === selectedAgent)?.name ?? "Mira"}</Text>
      <Text style={{ color: "#aab7d1", fontSize: 10, lineHeight: 16, marginTop: 4 }}>একই ডাউনলোড করা মডেল থেকে আলাদা Agent Role নির্বাচন করো। এগুলো আলাদা API বা আলাদা AI model নয়; প্রতিটি Role একই on-device model ব্যবহার করে।</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
        {AGENTS.map(agent => (
          <TouchableOpacity key={agent.id} disabled={!!busy} onPress={() => setSelectedAgent(agent.id)} style={{ borderWidth: 1, borderColor: selectedAgent === agent.id ? "#91aaff" : "#30415f", backgroundColor: selectedAgent === agent.id ? "#263d65" : "#0d1526", borderRadius: 9, paddingVertical: 8, paddingHorizontal: 10, opacity: busy ? 0.55 : 1 }}>
            <Text style={{ color: selectedAgent === agent.id ? "#ffffff" : "#aab7d1", fontSize: 10, fontWeight: "800" }}>{agent.name}{agent.isAdmin ? " · ADMIN" : ""}</Text>
          </TouchableOpacity>
        ))}
      </View>
      <Text style={{ color: "#aab7d1", fontSize: 12, lineHeight: 18, marginTop: 7 }}>ডিফল্ট Smooth Mode: Qwen3 0.6B Q4_K_M। বেশি সক্ষমতার জন্য 1.7B Quality Mode বেছে নিতে পারো। একবার ডাউনলোড হলে offline-এ চলবে; ২ GB-এর বেশি মডেল গ্রহণ করা হবে না।</Text>
      {MODELS.map(item => (
        <TouchableOpacity key={item.id} disabled={!!busy || !!loadedModel} onPress={() => { if (!busy && !loadedModel) setSelected(item.id); }} style={{ borderWidth: 1, borderColor: selected === item.id ? "#91aaff" : "#30415f", backgroundColor: selected === item.id ? "#202e49" : "#0d1526", borderRadius: 11, padding: 11, marginTop: 9, opacity: loadedModel ? 0.65 : 1 }}>
          <Text style={{ color: "#f3f5ff", fontSize: 12, fontWeight: "800" }}>{item.name} · {item.size}</Text>
          <Text style={{ color: "#aab7d1", fontSize: 10, marginTop: 4 }}>{item.description}</Text>
        </TouchableOpacity>
      ))}
      <View style={{ flexDirection: "row", gap: 8, marginTop: 10 }}>
        <TouchableOpacity disabled={!!busy || !!modelPath || !modelIndexReady || !modelIndexWritable} onPress={downloadSelectedModel} style={{ flex: 1, backgroundColor: "#8ba6ed", opacity: busy || modelPath || !modelIndexReady || !modelIndexWritable ? 0.45 : 1, borderRadius: 10, padding: 12, alignItems: "center" }}>
          <Text style={{ color: "#10182b", fontWeight: "900", fontSize: 10 }}>DOWNLOAD MODEL</Text>
        </TouchableOpacity>
        <TouchableOpacity disabled={!!busy || !modelPath || loadedModel === selected} onPress={loadSelectedModel} style={{ flex: 1, backgroundColor: "#3a527c", opacity: busy || !modelPath || loadedModel === selected ? 0.45 : 1, borderRadius: 10, padding: 12, alignItems: "center" }}>
          <Text style={{ color: "#f3f5ff", fontWeight: "900", fontSize: 10 }}>LOAD MODEL</Text>
        </TouchableOpacity>
      </View>
      {busy === "download" ? <View style={{ marginTop: 10 }}><View style={{ height: 6, backgroundColor: "#273650", borderRadius: 5, overflow: "hidden" }}><View style={{ height: 6, width: "100%", backgroundColor: "#91aaff", transform: [{ scaleX: progress / 100 }] }} /></View><Text style={{ color: "#aab7d1", fontSize: 10, marginTop: 5 }}>{progress}% · Downloading model…</Text></View> : null}
      {busy === "load" ? <View style={{ flexDirection: "row", alignItems: "center", marginTop: 10, gap: 8 }}><ActivityIndicator color="#91aaff" /><Text style={{ color: "#aab7d1", fontSize: 10 }}>মডেল প্রস্তুত হচ্ছে…</Text></View> : null}
      <Text style={{ color: "#91aaff", fontSize: 10, lineHeight: 16, marginTop: 10 }}>{status}</Text>
      {loadedModel ? <TouchableOpacity disabled={!!busy} onPress={unloadModel} style={{ alignSelf: "flex-start", paddingVertical: 8 }}><Text style={{ color: "#f1c77a", fontSize: 10, fontWeight: "800" }}>UNLOAD {loadedModel === selected ? "MODEL" : "PREVIOUS MODEL"} FROM RAM</Text></TouchableOpacity> : null}
      {modelPath && loadedModel !== selected ? <TouchableOpacity disabled={!!busy} onPress={removeSelectedModel} style={{ alignSelf: "flex-start", paddingVertical: 8 }}><Text style={{ color: "#f1c77a", fontSize: 10, fontWeight: "800" }}>DELETE DOWNLOADED MODEL</Text></TouchableOpacity> : null}
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: 15 }}>
        <Text style={{ color: "#f3f5ff", fontSize: 13, fontWeight: "800" }}>Offline chat · {messages.length} messages saved</Text>
        <TouchableOpacity disabled={!messages.length || busy === "chat"} onPress={clearConversation}><Text style={{ color: "#f1c77a", fontSize: 9, fontWeight: "800" }}>CLEAR CHAT</Text></TouchableOpacity>
      </View>
      <ScrollView style={{ maxHeight: 240, marginTop: 6 }} nestedScrollEnabled>
        {messages.map((message, index) => <View key={index} style={{ alignSelf: message.role === "user" ? "flex-end" : "flex-start", maxWidth: "92%", backgroundColor: message.role === "user" ? "#263d65" : "#1a2942", borderRadius: 11, padding: 10, marginVertical: 4 }}><Text style={{ color: "#edf2ff", fontSize: 12, lineHeight: 18 }}>{message.content || (busy === "chat" ? "…" : "")}</Text></View>)}
      </ScrollView>
      <TextInput value={input} onChangeText={setInput} editable={chatReady && loadedModel === selected && busy !== "chat"} multiline placeholder={loadedModel === selected ? "এখানে Local AI-কে লিখো…" : "আগে মডেল ডাউনলোড ও Load করো"} placeholderTextColor="#71809d" style={{ minHeight: 54, maxHeight: 110, backgroundColor: "#0b1424", borderColor: "#30415f", borderWidth: 1, borderRadius: 10, padding: 11, color: "#fff", textAlignVertical: "top", marginTop: 8 }} />
      <TouchableOpacity disabled={!chatReady || loadedModel !== selected || !!busy || !input.trim()} onPress={runLocalTeam} style={{ backgroundColor: "#3a527c", opacity: !chatReady || loadedModel !== selected || !!busy || !input.trim() ? 0.45 : 1, borderRadius: 10, padding: 12, alignItems: "center", marginTop: 7 }}>
        <Text style={{ color: "#f3f5ff", fontWeight: "900", fontSize: 10 }}>RUN LOCAL TEAM · ATLAS → SPECIALIST → QA → ATLAS</Text>
      </TouchableOpacity>
      <TouchableOpacity disabled={!chatReady || loadedModel !== selected || !!busy || !input.trim()} onPress={sendMessage} style={{ backgroundColor: "#8ba6ed", opacity: !chatReady || loadedModel !== selected || !!busy || !input.trim() ? 0.45 : 1, borderRadius: 10, padding: 13, alignItems: "center", marginTop: 8 }}>
        <Text style={{ color: "#10182b", fontWeight: "900", fontSize: 10 }}>{busy === "chat" ? "THINKING ON DEVICE…" : "SEND TO LOCAL AI →"}</Text>
      </TouchableOpacity>
      {busy === "chat" ? <View style={{ flexDirection: "row", alignItems: "center", gap: 7, marginTop: 7 }}><ActivityIndicator color="#91aaff" size="small" /><Text style={{ color: "#8090ae", fontSize: 10 }}>ফোনেই উত্তর তৈরি হচ্ছে</Text></View> : null}
    </View>
  );
}
