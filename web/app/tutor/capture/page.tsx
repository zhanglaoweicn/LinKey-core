"use client";
/**
 * LinkTutor · 拍题（2026-11-17，linktutor 分支）。
 * 与旧拍题页同一条读题管线：多图上传/拍照 → 同一会话顺序读题 →
 * 完成后直接进入原卷画布。读题并发闸与重试由 lib/homework-api 提供。
 */

import ReadCachePanel from "@/components/solve/ReadCachePanel";
import { confirmLearning } from "@/lib/confirm-learning";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  Camera,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  FileText,
  FileType2,
  ImagePlus,
  Layers,
  ListTree,
  Loader2,
  ScanLine,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  correctPageImage,
  createHomeworkSession,
  detectPageBoxes,
  discardHomeworkSession,
  fetchHomeworkSession,
  pdfToPages,
  readHomeworkPage,
  renameHomeworkSession,
  moveHomeworkSession,
} from "@/lib/homework-api";
import { cleanPaperTitle } from "@/lib/paper-title";
import { docxToPages } from "@/lib/docx-pages";
import { toJpeg, normalizeImage } from "@/lib/tutor-image";
import { cameraErrorMessage, openCameraStream, readCameraDeviceId } from "@/lib/camera";
import { CameraDevicePicker } from "@/components/camera/CameraDevicePicker";
import PhotoCropDialog from "@/components/camera/PhotoCropDialog";
import GradeBandMismatchDialog from "@/components/tutor/GradeBandMismatchDialog";
import {
  fetchProfiles,
  getActiveChildId,
  type TutorProfile,
} from "@/lib/tutor-profile-api";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";

interface Shot {
  id: string;
  dataUrl: string;
}

/** 读题完成后的分岔口：同一份卷子，两种看法。 */
interface ReadResult {
  sid: string;
  name: string;
  count: number;
  pages: number;
  /** 老师批改判错的题数（考试复盘入口） */
  wrong: number;
}

const MAX_SHOTS = 12;

export default function TutorCapturePage() {
  const { t } = useTranslation();
  const router = useRouter();
  const { activate: activateTutorProfile } = useTutorProfile();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const pdfRef = useRef<HTMLInputElement | null>(null);
  const docxRef = useRef<HTMLInputElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const [shots, setShots] = useState<Shot[]>([]);
  const [cropShot, setCropShot] = useState<Shot | null>(null);
  // 拍完先拉正再进裁切框（透视矫正，2026-11-26）
  const [rectifying, setRectifying] = useState(false);
  // 逐张拉正进度：一次加 12 张时不让用户只看到一个转圈。
  const [rectifyProgress, setRectifyProgress] = useState({ done: 0, total: 0 });
  // 已加进页列表的照片：可单独拉正（上传/拍完才发现歪了）
  const [deskewShot, setDeskewShot] = useState<Shot | null>(null);
  // 逐页状态（2026-11-26）：让"这页在读 / 读到了 / 没识别到 / 失败"一眼可见
  const [pageStates, setPageStates] = useState<Record<string, "reading" | "done" | "empty" | "failed">>({});
  const [readSecs, setReadSecs] = useState(0);
  // 快速题材框：这一页大概几道题（本地 OCR，2–4 秒），读完题后让位给逐页状态
  const [pageDetect, setPageDetect] = useState<Record<string, number>>({});
  const detectedRef = useRef<Set<string>>(new Set());
  const freshRead=useRef(false);
  const [reading, setReading] = useState(false);
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [result, setResult] = useState<ReadResult | null>(null);
  const [resultOpen, setResultOpen] = useState(false);
  const [bandPrompt, setBandPrompt] = useState<{
    sid: string;
    detected: string;
    current: TutorProfile | null;
    matching: TutorProfile[];
  } | null>(null);
  const [bandBusy, setBandBusy] = useState(false);
  const [resumeAt, setResumeAt] = useState<number | null>(null);
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraError, setCameraError] = useState("");
  const [cameraStarting, setCameraStarting] = useState(false);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [pdfChoice, setPdfChoice] = useState<{file: File; total: number; first: number; last: number} | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [docxBusy, setDocxBusy] = useState(false);
  const streamRef = useRef<MediaStream | null>(null);
  const readingRef = useRef(false);
  /** 当前这一批照片所在的会话；读题中途失败时保留，下一点接着读。 */
  const sessionRef = useRef("");
  /** 已经成功读过的照片 id；重试时跳过，避免重复归档/重复计费。 */
  const doneRef = useRef<Set<string>>(new Set());
  const shotsRef = useRef<Shot[]>([]);
  /** 卷名/首题跨“继续读题”保留：续读会跳过已读页，局部变量拿不到第一页的标题。 */
  const titleRef = useRef("");
  const firstTextRef = useRef("");
  const detectedBandRef = useRef("");

  useEffect(() => {
    shotsRef.current = shots;
  }, [shots]);

  const addFiles = useCallback(async (files: FileList | File[]) => {
    const images = Array.from(files).filter((f) => /^image\//i.test(f.type || ""));
    if (images.length === 0) {
      setError(t("Choose a JPG / PNG / WebP image."));
      return;
    }
    const room = Math.max(0, MAX_SHOTS - shotsRef.current.length);
    if (room === 0) {
      setNotice(t("Up to {{max}} pages — remove one first.", { max: MAX_SHOTS }));
      return;
    }
    const selected = images.slice(0, room);
    setError("");
    setNotice("");
    // 先解码并立刻放上缩略图，再逐张后台拉正：12 张 4K 图顺序拉正最多
    // 要等 60s，期间一张都看不到，用户会以为没加上。
    const accepted: Array<{ id: string; dataUrl: string }> = [];
    let tooLarge = 0;
    let unreadable = 0;
    for (const file of selected) {
      try {
        const raw = await normalizeImage(file);
        const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        accepted.push({ id, dataUrl: raw });
        setShots((prev) => (
          prev.length >= MAX_SHOTS ? prev : [...prev, { id, dataUrl: raw }]
        ));
      } catch (err) {
        if (err instanceof Error && err.message === "too large") tooLarge += 1;
        else unreadable += 1;
      }
    }
    if (accepted.length === 0) {
      setError(
        tooLarge > 0
          ? t("Each image must be under 30 MB. Compress it and try again.")
          : t("Some images could not be read (HEIC, for example). Convert them to JPG / PNG and try again."),
      );
      return;
    }
    let rectified = 0;
    setRectifyProgress({ done: 0, total: accepted.length });
    setRectifying(true);
    try {
      for (let i = 0; i < accepted.length; i += 1) {
        const item = accepted[i];
        const fixed = await correctPageImage(item.dataUrl);
        if (fixed.corrected) {
          rectified += 1;
          setShots((prev) => prev.map((shot) => (
            shot.id === item.id ? { ...shot, dataUrl: fixed.imageDataUrl } : shot
          )));
        }
        setRectifyProgress({ done: i + 1, total: accepted.length });
      }
    } finally {
      setRectifying(false);
    }
    const bits: string[] = [];
    if (rectified > 0) bits.push(t("Straightened {{count}} photos.", { count: rectified }));
    if (unreadable > 0) bits.push(t("{{count}} photos could not be read (HEIC, for example).", { count: unreadable }));
    if (tooLarge > 0) bits.push(t("{{count}} photos are over 30 MB and were skipped.", { count: tooLarge }));
    if (images.length > selected.length) {
      bits.push(t("Up to {{max}} pages — {{count}} photos ignored.", {
        max: MAX_SHOTS,
        count: images.length - selected.length,
      }));
    }
    if (bits.length) setNotice(bits.join(" "));
  }, [t]);

  // 支持 Ctrl+V 直接粘贴截图/网课题目：不用先存成文件再选。
  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      if (readingRef.current) return;
      const items = Array.from(event.clipboardData?.items || []);
      const files = items
        .filter((item) => item.kind === "file" && /^image\//i.test(item.type || ""))
        .map((item) => item.getAsFile())
        .filter((file): file is File => Boolean(file));
      if (files.length === 0) return;
      event.preventDefault();
      void addFiles(files);
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [addFiles]);

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    streamRef.current = null;
    setCameraOn(false);
  }, []);

  useEffect(() => () => stopCamera(), [stopCamera]);

  // 只给最后加的那页数题：12 张逐页跑 detect-page 实测 10s/张，会和正式
  // 读题抢 CPU/OCR；这里保留“刚拍这张拍全没有”的即时反馈即可。
  useEffect(() => {
    if (rectifying) return;
    const shot = shots[shots.length - 1];
    if (!shot || detectedRef.current.has(shot.id)) return;
    let alive = true;
    detectedRef.current.add(shot.id);
    void detectPageBoxes(shot.dataUrl).then((res) => {
      if (alive && res.ok) setPageDetect((prev) => ({ ...prev, [shot.id]: res.count }));
    });
    return () => {
      alive = false;
    };
  }, [shots, rectifying]);

  useEffect(() => {
    if (!reading) {
      setReadSecs(0);
      return;
    }
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setReadSecs(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [reading, router]);

  // 读题中离开会丢掉当前会话：关闭/刷新走 beforeunload，应用内链接走
  // 捕获阶段确认，避免误触侧栏或返回把已读页静默丢弃。
  useEffect(() => {
    if (!reading) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    const onClick = async (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      const anchor = target?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!anchor) return;
      const href = anchor.getAttribute("href") || "";
      if (!href.startsWith("/") || href.startsWith("/tutor/capture")) return;
      if (href.startsWith("//")) return;
      event.preventDefault();
      event.stopPropagation();
      if (await confirmLearning("离开会丢掉这一批还没读完的题目。", "离开")) {
        if (anchor.isConnected) router.push(href);
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    document.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("beforeunload", onBeforeUnload);
      document.removeEventListener("click", onClick, true);
    };
  }, [reading]);

  // 离开页面时丢掉“读到一半”的卷子：跨页续读只存在于当前页面状态，
  // 人走了就接不上，留在试卷集里只会是一条未命名的半页。
  useEffect(
    () => () => {
      const sid = sessionRef.current;
      if (sid) {
        sessionRef.current = "";
        void discardHomeworkSession(sid).catch(() => false);
      }
    },
    [],
  );

  const openCamera = async (preferredId?: string) => {
    setCameraError("");
    setError("");
    setCameraStarting(true);
    try {
      const result = await openCameraStream(preferredId ?? readCameraDeviceId());
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = result.stream;
      setDevices(result.devices);
      setDeviceId(result.deviceId);
      setCameraOn(true);
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = result.stream;
          void videoRef.current.play();
        }
      }, 50);
    } catch (err) {
      setCameraError(cameraErrorMessage(err, t("No camera available. Upload a photo instead.")));
    } finally {
      setCameraStarting(false);
    }
  };

  const snap = async () => {
    const video = videoRef.current;
    if (!video) return;
    const w = video.videoWidth;
    const h = video.videoHeight;
    if (!w || !h) {
      setCameraError(t("The camera is not ready yet — wait a moment and try again."));
      return;
    }
    if (shotsRef.current.length >= MAX_SHOTS) {
      stopCamera();
      setNotice(t("Up to {{max}} pages — remove one before shooting.", { max: MAX_SHOTS }));
      return;
    }
    // 预览是 3:4 竖屏，拍照也只取中间 3:4，避免“看到一页、拍下整条横屏”。
    const targetRatio = 3 / 4;
    let sx = 0;
    let sy = 0;
    let sw = w;
    let sh = h;
    if (w / h > targetRatio) {
      sw = Math.round(h * targetRatio);
      sx = Math.round((w - sw) / 2);
    } else {
      sh = Math.round(w / targetRatio);
      sy = Math.round((h - sh) / 2);
    }
    const dataUrl = toJpeg(video, sw, sh, undefined, { x: sx, y: sy, w: sw, h: sh });
    setCameraError("");
    stopCamera();
    // 先拉正再给裁切框：透视没纠正的照片，框正了也没用。
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setRectifyProgress({ done: 0, total: 0 });
    setRectifying(true);
    try {
      const fixed = await correctPageImage(dataUrl);
      setCropShot({ id, dataUrl: fixed.imageDataUrl });
      if (fixed.corrected) setNotice(t("Photo straightened."));
    } finally {
      setRectifying(false);
    }
  };

  const confirmCrop = (cropped: string | null, whole: Shot) => {
    const dataUrl = cropped || whole.dataUrl;
    setShots((prev) =>
      prev.length >= MAX_SHOTS ? prev : [...prev, { id: whole.id, dataUrl }],
    );
    setCropShot(null);
  };

  /** 丢掉没读完的半份卷子（改页/重来时），避免在试卷集里留下半页。 */
  const discardPending = useCallback(async () => {
    const sid = sessionRef.current;
    sessionRef.current = "";
    doneRef.current = new Set();
    titleRef.current = "";
    firstTextRef.current = "";
    detectedBandRef.current = "";
    setResumeAt(null);
    if (sid) await discardHomeworkSession(sid).catch(() => false);
  }, []);

  const removeShot = async (id: string) => {
    if (reading) return;
    // 已经读过任何一页：页号与照片会错位，整批重来最稳。
    if (sessionRef.current || doneRef.current.size > 0) await discardPending();
    setShots((prev) => prev.filter((s) => s.id !== id));
    setPageStates((prev) => {
      const next = { ...prev };
      delete next[id];
      return next;
    });
    setProgress({ done: 0, total: 0 });
    setError("");
    setNotice("");
  };

  /** 调页序：拍反了不用删掉重拍。读过题的批次先丢弃，避免页号和照片错位。 */
  const moveShot = async (id: string, delta: -1 | 1) => {
    if (reading) return;
    if (sessionRef.current || doneRef.current.size > 0) await discardPending();
    setShots((prev) => {
      const index = prev.findIndex((shot) => shot.id === id);
      const nextIndex = index + delta;
      if (index < 0 || nextIndex < 0 || nextIndex >= prev.length) return prev;
      const next = [...prev];
      [next[index], next[nextIndex]] = [next[nextIndex], next[index]];
      return next;
    });
    setError("");
    setNotice("");
  };

  const startRead = async () => {
    if (shots.length === 0 || readingRef.current || rectifying) return;
    readingRef.current = true;
    setReading(true);
    setError("");
    setNotice("");
    let sid = sessionRef.current;
    try {
      if (!sid) {
        sid = await createHomeworkSession();
        if (!sid) {
          setError(t("Could not start reading. Please try again."));
          return;
        }
        sessionRef.current = sid;
      }
      const total = shots.length;
      setProgress({ done: doneRef.current.size, total });
      for (let i = 0; i < shots.length; i += 1) {
        if (doneRef.current.has(shots[i].id)) {
          setProgress({ done: i + 1, total });
          continue;
        }
        const shotId = shots[i].id;
        setPageStates((prev) => ({ ...prev, [shotId]: "reading" }));
        const res = await readHomeworkPage({
          refresh:freshRead.current,
          imageDataUrl: shots[i].dataUrl,
          sessionId: sid,
        });
        if (!res.ok) {
          setResumeAt(i);
          setPageStates((prev) => ({ ...prev, [shotId]: "failed" }));
          // 三态分开说：连不上 / 超时 / 服务报错，处理动作不同
          const hintByKind: Record<string, string> = {
            network: t("Cannot reach the local service. Check it, then retry this page."),
            timeout: t("Reading timed out. Retry, or pick a faster reading model in settings."),
            server: res.error || t("The reading service returned an error."),
          };
          setError(
            t("Page {{n}} failed: {{reason}}. Pages already read are kept.", {
              n: i + 1,
              reason: hintByKind[res.kind || "server"] || res.error || t("Unknown reason"),
            }),
          );
          return;
        }
        // 请求成功但这页没题目：不打断整卷，标出来继续读下一页
        if ((res.problems?.length ?? 0) === 0) {
          setPageStates((prev) => ({ ...prev, [shotId]: "empty" }));
          setProgress({ done: i + 1, total });
          continue;
        }
        setPageStates((prev) => ({ ...prev, [shotId]: "done" }));
        doneRef.current.add(shots[i].id);
        if (!titleRef.current && res.paper_title) titleRef.current = res.paper_title;
        if (!firstTextRef.current && res.problems?.[0]?.question_text) {
          firstTextRef.current = res.problems[0].question_text;
        }
        if (!detectedBandRef.current && res.paper_grade_band) {
          detectedBandRef.current = res.paper_grade_band;
        }
        setProgress({ done: i + 1, total });
      }
      const clean = cleanPaperTitle(titleRef.current);
      const name =
        clean ||
        (firstTextRef.current
          ? `${t("Capture a problem")}·${cleanPaperTitle(firstTextRef.current).slice(0, 18)}`
          : "");
      if (name) await renameHomeworkSession(sid, name.slice(0, 40)).catch(() => false);
      // 整页读完直接进画布：原卷、题目框、讲题入口都在同一屏；
      // 想逐题看文字时，画布顶部仍有“列表”入口。
      const detail = await fetchHomeworkSession(sid).catch(() => null);
      if (!detail || !detail.ok) {
        setError(t("The problems were read, but the result is not ready yet. Tap Start reading to retry — pages already read will not be read again."));
        return;
      }
      const count = detail.problemCount ?? 0;
      if (count === 0) {
        await discardHomeworkSession(sid).catch(() => false);
        sessionRef.current = "";
        doneRef.current = new Set();
        titleRef.current = "";
        firstTextRef.current = "";
        setResumeAt(null);
        setError(t("No problems found in this batch. Try a sharper photo with even lighting."));
        return;
      }
      sessionRef.current = "";
      doneRef.current = new Set();
      titleRef.current = "";
      firstTextRef.current = "";
      setResumeAt(null);
      setResult({
        sid,
        name: name || detail.name || t("Untitled paper"),
        count,
        pages: detail.pages?.length ?? shots.length,
        wrong: (detail.problems ?? []).filter((p) => p.teacher_verdict === "incorrect").length,
      });
      setShots([]);
      const detected = detectedBandRef.current;
      if (detected) {
        const payload = await fetchProfiles().catch(() => null);
        const current =
          payload?.profiles.find((p) => p.id === getActiveChildId()) ||
          payload?.profiles.find((p) => p.id === payload.activeId) ||
          null;
        if (current && detected !== current.grade_band) {
          const matching = payload?.profiles.filter((p) => p.grade_band === detected) ?? [];
          if (matching.length) {
            setBandPrompt({ sid, detected, current, matching });
            return;
          }
        }
      }
      // 读完弹「怎么解」选择器（2026-12-09 恢复死流程）：整卷画布 / 题目列表
      // / 错题重看由学生自己选——直接跳画布会让学生错过「老师判错的题先重看」。
      setResultOpen(true);
    } catch {
      setError(t("Reading failed. Try again in a moment; if it keeps failing, restart LinKey. Pages already read are kept."));
    } finally {
      readingRef.current = false;
      setReading(false);
    }
  };

  const startOver = () => {
    setResult(null);
    setResultOpen(false);
    setShots([]);
    setPageStates({});
    setPageDetect({});
    detectedRef.current = new Set();
    setProgress({ done: 0, total: 0 });
    setError("");
    setNotice("");
    setResumeAt(null);
    titleRef.current = "";
    firstTextRef.current = "";
    detectedBandRef.current = "";
  };

  const openPaperCanvas = (_sid: string) => {
    // 学段归组确认后同样回「怎么解」选择器（与主成功路径一致，不直接跳画布）。
    setResultOpen(true);
  };

  const stayInCurrentProfile = () => {
    const pending = bandPrompt;
    setBandPrompt(null);
    if (pending) openPaperCanvas(pending.sid);
  };

  const moveToProfile = async (profile: TutorProfile) => {
    if (!bandPrompt || bandBusy) return;
    setBandBusy(true);
    const moved = await moveHomeworkSession(bandPrompt.sid, profile.id);
    if (!moved.ok) {
      setError(moved.error || t("Could not move the paper. Please try again."));
      setBandPrompt(null);
      setBandBusy(false);
      return;
    }
    try {
      const activated = await activateTutorProfile(profile.id);
      if (!activated) {
        setError(t("Could not switch learner profile. Please try again."));
        setBandBusy(false);
        return;
      }
      const pending = bandPrompt;
      setBandPrompt(null);
      setBandBusy(false);
      openPaperCanvas(pending.sid);
    } catch {
      setError(t("Could not switch learner profile. Please try again."));
      setBandBusy(false);
    }
  };

  const importPdf = useCallback(
    async (file: File, range?: {first:number;last:number}) => {
      if (pdfBusy || readingRef.current) return;
      setPdfBusy(true);
      setError("");
      setNotice("");
      try {
        const room = Math.max(0, MAX_SHOTS - shotsRef.current.length);
        if (room === 0) {
          setNotice(t("Up to {{max}} pages — remove one before importing.", { max: MAX_SHOTS }));
          return;
        }
        if (!range) setPdfChoice(null);
        const res = await pdfToPages(file, 150, range);
        if (!range && res.total && res.total > room) {
          setPdfChoice({file, total: res.total, first: 1, last: room});
          return;
        }
        if (!res.ok || !res.pages?.length) {
          setError(res.error || t("PDF conversion failed. Please try again."));
          return;
        }
        setPdfChoice(null);
        if (range) setNotice(`已加入原卷第 ${range.first} 至 ${range.last} 页，共 ${res.pages.length} 页。`);
        const pages = res.pages.slice(0, room);
        setShots((prev) => {
          const next = [...prev];
          for (const pg of pages) {
            if (next.length >= MAX_SHOTS) break;
            next.push({
              id: `pdf-${pg.page}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              dataUrl: pg.data_url,
            });
          }
          return next;
        });
        if (res.pages.length > pages.length) {
          setNotice(
            t("This PDF has {{total}} pages; only the first {{added}} were added (limit {{max}} pages).", {
              total: res.pages.length,
              added: pages.length,
              max: MAX_SHOTS,
            }),
          );
        }
      } catch {
        setError(t("PDF import failed. Please try again."));
      } finally {
        setPdfBusy(false);
      }
    },
    [pdfBusy, t],
  );

  const importDocx = useCallback(
    async (file: File) => {
      if (docxBusy || readingRef.current) return;
      setDocxBusy(true);
      setError("");
      setNotice("");
      try {
        const res = await docxToPages(file);
        if (!res.ok || !res.pages?.length) {
          setError(
            res.code === "legacy"
              ? t("This is an old .doc file — open it in Word and save as .docx.")
              : res.code === "empty"
                ? t("This document has no readable content.")
                : t("Word import failed. Please try again."),
          );
          return;
        }
        const room = Math.max(0, MAX_SHOTS - shotsRef.current.length);
        if (room === 0) {
          setNotice(t("Up to {{max}} pages — remove one before importing.", { max: MAX_SHOTS }));
          return;
        }
        const pages = res.pages.slice(0, room);
        setShots((prev) => {
          const next = [...prev];
          for (const pg of pages) {
            if (next.length >= MAX_SHOTS) break;
            next.push({
              id: `docx-${pg.page}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              dataUrl: pg.data_url,
            });
          }
          return next;
        });
        if ((res.total || pages.length) > pages.length) {
          setNotice(
            t("This Word file has {{total}} pages; only the first {{added}} were added (limit {{max}} pages).", {
              total: res.total || pages.length,
              added: pages.length,
              max: MAX_SHOTS,
            }),
          );
        }
      } catch {
        setError(t("Word import failed. Please try again."));
      } finally {
        setDocxBusy(false);
      }
    },
    [docxBusy, t],
  );

  const step = result ? 3 : shots.length > 0 ? 2 : 1;
  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/tutor" className="lt-link -ml-1 inline-flex items-center gap-1">
            <ArrowLeft size={13} />
            {t("Back to today")}
          </Link>
          <h1 className="lt-h1 mt-1">{t("Capture a whole page into one paper")}</h1>
          <p className="lt-sub">
            {t("Whole-page photo or PDF → problems boxed automatically → paper and problem list. Only one problem?")}
            <Link href="/tutor/chat" className="lt-link ml-1">{t("Ask one problem")}</Link>
          </p>
        </div>
        <div className="lt-steps">
          <span className="lt-step" data-on={step === 1 ? "true" : "false"}><b>1</b> {t("Capture / import")}</span>
          <span className="lt-step" data-on={step === 2 ? "true" : "false"}><b>2</b> {t("Read & detect")}</span>
          <span className="lt-step" data-on={step === 3 ? "true" : "false"}><b>3</b> {t("Pick how to solve")}</span>
        </div>
      </header>
      <ReadCachePanel fresh={freshRead} disabled={reading}/>

      {/* 读完后保留的落点：关掉弹窗也不会“眼前一空”。 */}
      {result ? (
        <section className="lt-card p-4">
          <div className="flex items-start gap-3">
            <span className="grid h-9 w-9 flex-none place-items-center rounded-xl bg-[rgba(225,91,56,0.1)] text-[var(--lt-coral)]">
              <Sparkles size={16} strokeWidth={1.9} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[11px] font-semibold tracking-[0.08em] text-[var(--lt-muted)]">
                {t("Just read")}
              </p>
              <p className="mt-1 truncate text-[14px] font-semibold">{result.name}</p>
              <p className="mt-1 text-[11.5px] text-[var(--lt-muted)]">
                {t("{{count}} pages", { count: result.pages })} ·{" "}
                {t("{{count}} problems found", { count: result.count })}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Link
                  href={`/tutor/canvas?sid=${encodeURIComponent(result.sid)}`}
                  className="lt-btn lt-btn-primary lt-btn-sm"
                >
                  {t("Open canvas")} <ChevronRight size={13} />
                </Link>
                <Link
                  href={`/tutor/paper?sid=${encodeURIComponent(result.sid)}`}
                  className="lt-btn lt-btn-soft lt-btn-sm"
                >
                  {t("View problem list")}
                </Link>
                <button type="button" onClick={startOver} className="lt-btn lt-btn-ghost lt-btn-sm">
                  {t("Capture another")}
                </button>
              </div>
            </div>
          </div>
        </section>
      ) : null}

      {!result ? <section className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        <button type="button" onClick={() => fileRef.current?.click()} disabled={reading || pdfBusy || docxBusy} className="lt-action-tile lt-tone-coral text-left">
          <ImagePlus size={18} strokeWidth={1.9} />
          <span className="lt-action-tile-title">{t("Upload photos")}</span>
          <span className="lt-action-tile-sub">{t("Select several at once")}</span>
        </button>
        <button type="button" onClick={() => void openCamera()} disabled={reading || pdfBusy || docxBusy} className="lt-action-tile lt-tone-amber text-left">
          <Camera size={18} strokeWidth={1.9} />
          <span className="lt-action-tile-title">{t("Open camera")}</span>
          <span className="lt-action-tile-sub">{t("Frame the page and keep it sharp")}</span>
        </button>
        <button type="button" onClick={() => pdfRef.current?.click()} disabled={reading || pdfBusy || docxBusy} className="lt-action-tile lt-tone-teal text-left">
          {pdfBusy ? <Loader2 size={18} className="animate-spin" /> : <FileText size={18} strokeWidth={1.9} />}
          <span className="lt-action-tile-title">{pdfBusy ? t("Converting…") : t("Import PDF")}</span>
          <span className="lt-action-tile-sub">每次最多 12 页，长卷可选页</span>
        </button>
        <button type="button" onClick={() => docxRef.current?.click()} disabled={reading || pdfBusy || docxBusy} className="lt-action-tile lt-tone-indigo text-left">
          {docxBusy ? <Loader2 size={18} className="animate-spin" /> : <FileType2 size={18} strokeWidth={1.9} />}
          <span className="lt-action-tile-title">{docxBusy ? t("Converting…") : t("Import Word")}</span>
          <span className="lt-action-tile-sub">.docx · 最多 12 页</span>
        </button>
      </section> : null}

      {!result && pdfChoice && (
        <form className="lt-card space-y-3 p-4" onSubmit={e => {
          e.preventDefault();
          void importPdf(pdfChoice.file, pdfChoice);
        }}>
          <p className="break-all font-semibold">{pdfChoice.file.name} · 共 {pdfChoice.total} 页</p>
          <p>本次还可以加入 {MAX_SHOTS - shots.length} 页。选好要做的部分，剩下的页可下次再导入。</p>
          <div className="flex flex-wrap items-center gap-3">
            {(["first", "last"] as const).map(key => <label key={key}>{key === "first" ? "起始页" : "结束页"} <input type="number" required className="lt-input !w-24" min={1} max={pdfChoice.total} value={pdfChoice[key] || ""} onChange={e => setPdfChoice({...pdfChoice,[key]:Number(e.target.value)})} /></label>)}
            <button disabled={pdfBusy || reading || pdfChoice.last < pdfChoice.first || pdfChoice.last - pdfChoice.first >= MAX_SHOTS - shots.length} className="lt-btn lt-btn-primary">导入所选页</button>
            <button type="button" className="lt-btn lt-btn-soft" disabled={pdfBusy} onClick={()=>setPdfChoice(null)}>取消</button>
          </div>
          {pdfChoice.last < pdfChoice.first ? <p role="alert">结束页不能小于起始页。</p> : pdfChoice.last - pdfChoice.first >= MAX_SHOTS - shots.length ? <p role="alert">选得太多了，请缩小页码范围。</p> : null}
        </form>
      )}

      {!result && shots.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] text-[var(--lt-muted)]">
            {t("{{count}} pages added — choose canvas or problem list after reading.", { count: shots.length })}
          </span>
          <span className="flex-1" />
          <button
            type="button"
            onClick={() => void startRead()}
            disabled={reading || pdfBusy || docxBusy || rectifying}
            className="lt-btn lt-btn-primary lt-btn-lg"
          >
            {rectifying ? (
              <>
                <Loader2 size={14} className="animate-spin" />
                {rectifyProgress.total > 0
                  ? `正在拉正 ${rectifyProgress.done}/${rectifyProgress.total}`
                  : "正在拉正…"}
              </>
            ) : reading ? (
              <>
                <Loader2 size={14} className="animate-spin" />
                {readSecs >= 3
                  ? t("Reading {{done}}/{{total}} · {{secs}}s", {
                      done: Math.min(progress.done + 1, progress.total),
                      total: progress.total,
                      secs: readSecs,
                    })
                  : t("Reading {{done}}/{{total}}", {
                      done: Math.min(progress.done + 1, progress.total),
                      total: progress.total,
                    })}
              </>
            ) : resumeAt !== null ? (
              <>{t("Retry page {{n}}", { n: resumeAt + 1 })} <ChevronRight size={14} /></>
            ) : (
              <>{t("Start reading ({{count}} pages)", { count: shots.length })} <ChevronRight size={14} /></>
            )}
          </button>
        </div>
      ) : null}

      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(e) => {
          if (e.target.files) void addFiles(e.target.files);
          e.target.value = "";
        }}
      />
      <input
        ref={pdfRef}
        type="file"
        accept="application/pdf"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          void importPdf(file);
        }}
      />

      <input
        ref={docxRef}
        type="file"
        accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          void importDocx(file);
        }}
      />

      {error ? (
        <p className="rounded-xl border border-[rgba(197,58,44,0.24)] bg-[rgba(197,58,44,0.07)] px-3.5 py-2.5 text-[12.5px] text-[#b23a2c]" role="alert">{error}</p>
      ) : null}
      {cameraError ? (
        <p className="rounded-xl bg-[var(--lt-surface-2)] px-3.5 py-2.5 text-[12.5px] text-[var(--lt-muted)]">{cameraError}</p>
      ) : null}
      {notice ? (
        <p className="rounded-xl border border-[rgba(221,154,46,0.28)] bg-[rgba(221,154,46,0.08)] px-3.5 py-2.5 text-[12.5px] text-[#8a6a24]">
          {notice}
        </p>
      ) : null}

      {!result ? (shots.length === 0 ? (
        <div
          className="lt-drop"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const dropped = Array.from(e.dataTransfer.files || []);
            if (dropped.length === 0) return;
            const images = dropped.filter((f) => /^image\//i.test(f.type || ""));
            if (images.length > 0) {
              void addFiles(images);
              return;
            }
            const pdf = dropped.find((f) => f.type === "application/pdf");
            if (pdf) {
              void importPdf(pdf);
              return;
            }
            const docx = dropped.find((f) => /\.docx?$/i.test(f.name || ""));
            if (docx) {
              void importDocx(docx);
              return;
            }
            setError(t("Drop photos, or import a PDF / Word file."));
          }}
        >
          <div className="lt-drop-stack" aria-hidden="true">
            <span className="lt-drop-sheet" />
            <span className="lt-drop-sheet" />
            <span className="lt-drop-sheet" />
            <span className="lt-drop-camera"><Camera size={19} strokeWidth={2} /></span>
          </div>
          <div>
            <div className="text-[15px] font-semibold">{t("Drop this page here")}</div>
            <p className="mt-1 text-[12px] text-[var(--lt-muted)]">{t("Use any option above, or drop photos / PDF / Word here · multi-page supported")}</p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-1.5 text-[10.5px] text-[var(--lt-muted)]">
            <span className="lt-chip" data-tone="teal">{t("Boxes detected automatically")}</span>
            <span className="lt-chip" data-tone="indigo">{t("Multi-page, one paper")}</span>
            <span className="lt-chip" data-tone="amber">{t("Paper kept for 30 days")}</span>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
          {shots.map((shot, i) => (
            <div key={shot.id} className="lt-shot group">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={shot.dataUrl} alt={t("Page {{n}}", { n: i + 1 })} className="h-44 w-full object-contain" />
              <span className="absolute left-2 top-2 rounded-full bg-black/55 px-2 py-0.5 text-[10.5px] font-medium text-white backdrop-blur">
                {t("Page {{n}}", { n: i + 1 })}
              </span>
              {!reading && pageDetect[shot.id] !== undefined ? (
                <span
                  className={`absolute bottom-2 left-2 rounded-full px-2 py-0.5 text-[10px] font-medium text-white backdrop-blur ${
                    pageDetect[shot.id] > 0 ? "bg-[rgba(47,122,82,0.8)]" : "bg-[rgba(178,120,20,0.85)]"
                  }`}
                >
                  {pageDetect[shot.id] > 0
                    ? t("{{count}} problems found", { count: pageDetect[shot.id] })
                    : t("No problem numbers — make sure the whole page is in frame")}
                </span>
              ) : null}
              {pageStates[shot.id] ? (
                <span
                  className={`absolute bottom-2 left-2 rounded-full px-2 py-0.5 text-[10px] font-medium text-white backdrop-blur ${
                    pageStates[shot.id] === "done"
                      ? "bg-[rgba(47,122,82,0.82)]"
                      : pageStates[shot.id] === "empty"
                        ? "bg-[rgba(178,120,20,0.85)]"
                        : pageStates[shot.id] === "failed"
                          ? "bg-[rgba(197,58,44,0.85)]"
                          : "bg-black/55"
                  }`}
                >
                  {pageStates[shot.id] === "reading"
                    ? t("Reading…")
                    : pageStates[shot.id] === "done"
                      ? t("Recognized")
                      : pageStates[shot.id] === "empty"
                        ? t("No problems found")
                        : t("Failed on this page")}
                </span>
              ) : null}
              <button
                type="button"
                aria-label={t("Straighten page {{n}}", { n: i + 1 })}
                disabled={reading}
                onClick={() => setDeskewShot(shot)}
                className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded-full bg-black/55 px-2 py-1 text-[10.5px] text-white backdrop-blur transition-opacity disabled:opacity-40"
              >
                <ScanLine size={11} /> {t("Straighten")}
              </button>
              <button
                type="button"
                aria-label={t("Remove page {{n}}", { n: i + 1 })}
                disabled={reading}
                onClick={() => void removeShot(shot.id)}
                className="absolute right-2 top-2 grid h-7 w-7 place-items-center rounded-full bg-black/55 text-white opacity-0 backdrop-blur transition-opacity group-hover:opacity-100 disabled:opacity-40"
              >
                <Trash2 size={12} />
              </button>
              <div className="absolute right-2 top-11 flex flex-col gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                <button
                  type="button"
                  aria-label={t("Move page {{n}} up", { n: i + 1 })}
                  disabled={reading || i === 0}
                  onClick={() => void moveShot(shot.id, -1)}
                  className="grid h-7 w-7 place-items-center rounded-full bg-black/55 text-white backdrop-blur disabled:opacity-25"
                >
                  <ChevronUp size={12} />
                </button>
                <button
                  type="button"
                  aria-label={t("Move page {{n}} down", { n: i + 1 })}
                  disabled={reading || i === shots.length - 1}
                  onClick={() => void moveShot(shot.id, 1)}
                  className="grid h-7 w-7 place-items-center rounded-full bg-black/55 text-white backdrop-blur disabled:opacity-25"
                >
                  <ChevronDown size={12} />
                </button>
              </div>
            </div>
          ))}
          {shots.length < MAX_SHOTS ? (
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={reading}
              className="flex h-44 flex-col items-center justify-center gap-1.5 rounded-[14px] border-[1.5px] border-dashed border-[#d9c8a9] bg-[rgba(255,253,247,0.7)] text-[12px] text-[var(--lt-muted)] transition-colors hover:border-[rgba(225,91,56,0.5)] hover:text-[var(--lt-coral)] disabled:opacity-50"
            >
              <ImagePlus size={18} strokeWidth={1.8} />
              {t("Add another page")}
            </button>
          ) : null}
        </div>
      )) : null}

      {/* 读题完成 · 选择解题方式（画布 / 题目列表，同一份卷子） */}
      {resultOpen && result ? (
        <div
          className="lt-dialog-backdrop fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label={t("Choose how to solve")}
          onClick={() => setResultOpen(false)}
        >
          <div
            className="lt-card w-full max-w-[640px] overflow-hidden !bg-[var(--lt-surface)] shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="relative overflow-hidden px-5 pb-4 pt-5" style={{ background: "linear-gradient(135deg,#241c16,#48281c)" }}>
              <span className="lt-hero-orb" aria-hidden="true" />
              <div className="relative z-10 flex items-start gap-3">
                <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white/10 text-[#ffb37e]">
                  <Sparkles size={17} strokeWidth={1.9} />
                </span>
                <div className="min-w-0 flex-1">
                  <h2 className="text-[17px] font-semibold text-[#fff7ec]">{t("Paper read. How do you want to solve it?")}</h2>
                  <p className="mt-1 text-[12px] text-[rgba(255,236,219,0.72)]">
                    <span className="font-medium text-[#ffe8d5]">{result.name}</span>
                    <span className="mx-1.5">·</span>
                    {t("{{count}} pages", { count: result.pages })} ·{" "}
                    {t("{{count}} problems found", { count: result.count })}
                    {result.wrong > 0 ? (
                      <>
                        <span className="mx-1.5">·</span>
                        <span className="text-[#ffb37e]">
                          {t("Teacher marked {{count}} wrong", { count: result.wrong })}
                        </span>
                      </>
                    ) : null}
                    <span className="mx-1.5">·</span>
                    {t("Switch anytime")}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label={t("Later")}
                  onClick={() => setResultOpen(false)}
                  className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-[rgba(255,236,219,0.7)] hover:bg-white/10 hover:text-white"
                >
                  <X size={14} />
                </button>
              </div>
            </div>

            {result.wrong > 0 ? (
              <button
                type="button"
                onClick={() =>
                  router.push(`/tutor/paper?sid=${encodeURIComponent(result.sid)}&review=1`)
                }
                className="mt-3 flex w-full items-center gap-3 border-y border-[var(--lt-line)] bg-[rgba(225,91,56,0.06)] px-4 py-3 text-left transition-colors hover:bg-[rgba(225,91,56,0.1)]"
              >
                <span className="grid h-8 w-8 flex-none place-items-center rounded-[10px] bg-[rgba(225,91,56,0.14)] text-[var(--lt-coral)]">
                  <FileText size={15} strokeWidth={1.9} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold">
                    {t("Review the {{count}} problems the teacher marked wrong", { count: result.wrong })}
                  </span>
                  <span className="mt-0.5 block text-[11px] text-[var(--lt-muted)]">
                    {t("Wrong problems are already in the mistake notebook; review the cause, the right approach and the knowledge points one by one.")}
                  </span>
                </span>
                <ChevronRight size={14} className="flex-none text-[var(--lt-coral)]" />
              </button>
            ) : null}

            <div className="grid gap-2.5 p-4 sm:grid-cols-2">
              <button
                type="button"
                onClick={() => router.push(`/tutor/canvas?sid=${encodeURIComponent(result.sid)}`)}
                className="group flex flex-col rounded-[16px] border border-[rgba(225,91,56,0.35)] bg-[rgba(225,91,56,0.06)] p-4 text-left transition-all hover:bg-[rgba(225,91,56,0.09)] active:scale-[0.99]"
              >
                <div className="flex items-center gap-2">
                  <span className="grid h-7 w-7 place-items-center rounded-[9px] bg-[rgba(225,91,56,0.14)] text-[var(--lt-coral)]">
                    <Layers size={15} strokeWidth={2} />
                  </span>
                  <span className="text-[14px] font-semibold">{t("Whole paper")}</span>
                  <span className="lt-chip" data-tone="coral">{t("Recommended")}</span>
                </div>
                <p className="mt-2 flex-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">
                  {t("Tap problems right on the paper — boxes are already drawn. Flip across pages, note as you go, drag one into the mistake notebook.")}
                </p>
                <span className="lt-btn lt-btn-primary lt-btn-sm mt-3 self-start">
                  {t("Open canvas")} <ChevronRight size={13} className="transition-transform group-hover:translate-x-0.5" />
                </span>
              </button>

              <button
                type="button"
                onClick={() => router.push(`/tutor/paper?sid=${encodeURIComponent(result.sid)}`)}
                className="group flex flex-col rounded-[16px] border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-4 text-left transition-all hover:border-[rgba(91,110,225,0.4)] hover:bg-white active:scale-[0.99]"
              >
                <div className="flex items-center gap-2">
                  <span className="grid h-7 w-7 place-items-center rounded-[9px] bg-[rgba(91,110,225,0.12)] text-[var(--lt-indigo)]">
                    <ListTree size={15} strokeWidth={2} />
                  </span>
                  <span className="text-[14px] font-semibold">{t("Problem list")}</span>
                </div>
                <p className="mt-2 flex-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">
                  {t("One problem per row, with knowledge points and status. Best for going through them in order.")}
                </p>
                <span className="lt-btn lt-btn-soft lt-btn-sm mt-3 self-start group-hover:border-[rgba(91,110,225,0.45)] group-hover:text-[var(--lt-indigo)]">
                  {t("View problem list")} <ChevronRight size={13} className="transition-transform group-hover:translate-x-0.5" />
                </span>
              </button>
            </div>

            <div className="flex items-center justify-between border-t border-[var(--lt-line)] px-4 py-3 text-[11px] text-[var(--lt-muted)]">
              <span>{t("Switch anytime on the problem page — progress is kept.")}</span>
              <button
                type="button"
                onClick={startOver}
                className="lt-link"
              >
                {t("Capture another")}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {cameraOn ? (
        <div className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-3 bg-black/70 p-6">
          <div className="relative w-[min(420px,46.5vh)] max-w-full overflow-hidden rounded-xl bg-black">
            <video ref={videoRef} className="aspect-[3/4] w-full object-cover" muted playsInline />
            <button type="button" aria-label={t("Close camera")} onClick={stopCamera} className="absolute right-2 top-2 grid h-8 w-8 place-items-center rounded-full bg-black/60 text-white">
              <X size={15} />
            </button>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2 rounded-xl bg-white/95 px-3 py-2">
            <CameraDevicePicker
              devices={devices}
              deviceId={deviceId}
              starting={cameraStarting}
              onChange={(id) => {
                setDeviceId(id);
                void openCamera(id);
              }}
            />
            <button type="button" onClick={() => void snap()} className="rounded-full bg-[var(--primary)] px-6 py-2 text-[13px] font-medium text-[var(--primary-foreground)]">
               {t("Capture this page")}
            </button>
          </div>
        </div>
      ) : null}

      <PhotoCropDialog
        open={Boolean(deskewShot)}
        src={deskewShot?.dataUrl || ""}
        title={t("Straighten this page")}
        hint={t("Drag the four dots to the page corners; the page is replaced once straightened.")}
        initialTab="deskew"
        deskewOnly
        onCancel={() => setDeskewShot(null)}
        onConfirm={(fixed) => {
          if (!fixed || !deskewShot) {
            setDeskewShot(null);
            return;
          }
          const id = deskewShot.id;
          setShots((prev) => prev.map((item) => (item.id === id ? { ...item, dataUrl: fixed } : item)));
          setDeskewShot(null);
          setNotice(t("This page has been straightened."));
          // 拉正后画面变了，重新数一遍题
          detectedRef.current.delete(id);
          setPageDetect((prev) => {
            const next = { ...prev };
            delete next[id];
            return next;
          });
          void detectPageBoxes(fixed).then((res) => {
            if (res.ok) setPageDetect((prev) => ({ ...prev, [id]: res.count }));
          });
        }}
      />

      {rectifying ? (
        <div className="pointer-events-none fixed bottom-6 left-1/2 z-[95] inline-flex -translate-x-1/2 items-center gap-2 rounded-full bg-[rgba(28,24,22,0.88)] px-4 py-2 text-[12px] text-white/90 shadow-lg">
          <Loader2 size={14} className="animate-spin" />
          {rectifyProgress.total > 0
            ? t("Straightening {{done}}/{{total}} photos…", {
                done: rectifyProgress.done,
                total: rectifyProgress.total,
              })
            : t("Straightening the photo…")}
        </div>
      ) : null}

      <PhotoCropDialog
        open={Boolean(cropShot)}
        src={cropShot?.dataUrl || ""}
        title={t("Crop the area you need")}
        hint={t("Use the whole page to read everything, or crop a single problem for a faster read.")}
        wholeLabel={t("Use the whole page")}
        confirmLabel={t("Use the selection")}
        onCancel={() => setCropShot(null)}
        onConfirm={(cropped) => {
          if (cropShot) confirmCrop(cropped, cropShot);
        }}
      />

      <GradeBandMismatchDialog
        open={Boolean(bandPrompt)}
        detectedBand={bandPrompt?.detected || ""}
        currentProfile={bandPrompt?.current || null}
        matchingProfiles={bandPrompt?.matching || []}
        busy={bandBusy}
        onStay={stayInCurrentProfile}
        onMove={(profile) => void moveToProfile(profile)}
      />
    </div>
  );
}
