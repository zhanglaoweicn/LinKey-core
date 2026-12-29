"use client";
/**
 * CameraCaptureModal — 高拍仪/摄像头拍照导入 + 拍题读题。
 *
 * 高拍仪在系统里就是一只普通 UVC 摄像头，所以取景走标准 getUserMedia。
 * 快门之后三条路：
 *  ① 使用照片 —— JPEG 直接进附件管线（onCapture），后端零改动；
 *  ② 整页读题 —— 整页交给 /api/homework/read 结构化；
 *  ③ 框选读题 —— ShotCropper 圈出某道题（focus_box）再读。
 * 读出的题目卡上"讲解"把题面 + 裁图经 onExplain 交回宿主（聊天输入栏）。
 *
 * 确定性纪律：预览不做镜像（文档不能镜像）；旋转只发生在快门那一刻。
 */

import ReadCachePanel from "@/components/solve/ReadCachePanel";
import {PageWatch} from "@/lib/page-watch"
import {StudyCoach} from "./StudyCoach"
import {WorkReview} from "./WorkReview"
import RegionLesson from "@/components/camera/RegionLesson"
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Camera,
  Check,
  Crop,
  FileUp,
  LayoutDashboard,
  ListOrdered,
  Loader2,
  Maximize2,
  RefreshCw,
  RotateCw,
  ScanLine,
  VideoOff,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { browserStorage } from "@/shared/storage";
import {
  createHomeworkSession,
  problemKpLabels,
  readHomeworkPage,
  problemPromptText,
  renameHomeworkSession,
  moveHomeworkSession,
  type HomeworkProblem,
  type HomeworkReadResult,
} from "@/lib/homework-api";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import QuestionReview from "@/components/solve/QuestionReview";
import { questionLabel, missingNumbers } from "@/lib/question-label";
import { bbox1000 } from "@/lib/bbox";
import { cropProblemImage } from "@/lib/problem-crop";
import { correctPageImage } from "@/lib/homework-api";
import PageDeskew from "@/components/homework/PageDeskew";
import { cleanPaperTitle } from "@/lib/paper-title";
import { logSeedEvent } from "@/lib/seed-log";
import { scopedUrl } from "@/lib/workspace-scope";
import { CAMERA_DEVICE_KEY, CameraOpenError, openCameraStream } from "@/lib/camera";
import { READ_JPEG_QUALITY, fitReadSize } from "@/lib/image-fit";
import { preflightHint, preflightImage } from "@/lib/image-preflight";
import { CameraDevicePicker } from "@/components/camera/CameraDevicePicker";
import Tooltip from "@/shared/ui/Tooltip";
import ShotCropper, { type NormalizedBox } from "@/components/homework/ShotCropper";
import SolveModePicker from "@/components/solve/SolveModePicker";
import ProblemThumb from "@/components/solve/ProblemThumb";
import ProblemImagePreview from "@/components/solve/ProblemImagePreview";
import { buildSolvePrompt, INSTANT_SOLVE_MODES, SOLVE_MODE_NOTICES, type SolveModeId } from "@/lib/solve-modes";
import { notify } from "@/lib/notifications";
import {
  activateProfile,
  fetchProfiles,
  getActiveChildId,
  type TutorProfile,
} from "@/lib/tutor-profile-api";
import GradeBandMismatchDialog from "@/components/tutor/GradeBandMismatchDialog";

export interface CameraCaptureModalProps {
  open: boolean;
  onClose: () => void;
  /** 快门确认后回调；File 已是 image/jpeg，可直接进附件管线 */
  onCapture: (file: File) => void;
  /** 拍题讲解回调：题面 + 裁图（data URL）交回宿主（聊天输入栏 prefill + 附件） */
  onExplain?: (payload: {
    text: string;
    /** 已按统一解题方式拼好的完整提示词；宿主直接使用，别再二次拼装。 */
    prompt?: string;
    /** 干净题面，不含提示词。 */
    questionText?: string;
    imageDataUrl: string;
    /** 本次读题所属的原卷会话（“问一道题”据此归档到试题集） */
    sessionId?: string;
    /** 被讲解的那道题（据此收进错题本） */
    problem?: HomeworkProblem;
    /** 交接给聊天的能力：普通讲解 / 动画 / 视频课件 / 先讲思路 */
    capability?: "deep_solve" | "math_animator" | "visualize" | "video_lesson" | "guided";
  }) => void;
  /** “问一道题”必须经过读题，才能归档到试题集/错题本；隐藏“仅使用照片”。 */
  requireReading?: boolean;
  /** 从附件上传的整页图片：直接进入框选/读题，不再打开摄像头。 */
  initialImage?: { dataUrl: string; name?: string } | null;
}

type CameraState = "starting" | "ready" | "denied" | "unavailable";
type Step = "camera" | "cropper" | "results";

/** 在 240px 灰度图上算拉普拉斯方差：值越低越糊（2026-11-26 模糊择优）。 */
function frameSharpness(source: HTMLCanvasElement): number {
  const width = 240;
  const height = Math.max(1, Math.round(source.height * (width / Math.max(1, source.width))));
  const small = document.createElement("canvas");
  small.width = width;
  small.height = height;
  const ctx = small.getContext("2d", { willReadFrequently: true });
  if (!ctx) return 0;
  ctx.drawImage(source, 0, 0, width, height);
  const { data } = ctx.getImageData(0, 0, width, height);
  const gray = new Float32Array(width * height);
  for (let i = 0, j = 0; i < data.length; i += 4, j += 1) {
    gray[j] = data[i] * 0.299 + data[i + 1] * 0.587 + data[i + 2] * 0.114;
  }
  let sum = 0;
  let sumSq = 0;
  let count = 0;
  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const idx = y * width + x;
      const lap = -4 * gray[idx] + gray[idx - 1] + gray[idx + 1] + gray[idx - width] + gray[idx + width];
      sum += lap;
      sumSq += lap * lap;
      count += 1;
    }
  }
  if (!count) return 0;
  const mean = sum / count;
  return sumSq / count - mean * mean;
}

/** 低于这个值提示"有点糊"（240px 灰度的拉普拉斯方差，实测清晰卷 600+、糊 40 以下）。 */
const BLUR_HINT_THRESHOLD = 120;

export default function CameraCaptureModal({
  open,
  onClose,
  onCapture,
  onExplain,
  requireReading = false,
  initialImage = null,
}: CameraCaptureModalProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  /** 上传图片只自动读一次；同一张图重开才重新读。 */
  const autoReadRef = useRef<string | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState<string>("");
  const [rotation, setRotation] = useState(0); // 快门时的顺时针旋转角（90 的倍数）
  const [state, setState] = useState<CameraState>("starting");
  const [shot, setShot] = useState<{ url: string; dataUrl: string; id: number } | null>(null);
  /**
   * 整页原图（始终是整页，框选后也不换）。
   *
   * `shot` 会在框选确认后被换成裁出的题图——那是给聊天的附件和小图预览用的。
   * 而题目卡片的缩略图与放大预览都按「相对整页的 bbox」定位，底图一旦变成
   * 裁图就对不上框，学生看到的是错位的半道题（2026-12-09 修）。
   */
  const [pageUrl, setPageUrl] = useState("");
  // 拍完先拉正再预览：透视没纠正，框选和读题都会歪（2026-11-26）
  const [rectifying, setRectifying] = useState(false);
  // 照片拍歪、自动检测又找不到纸边时，让用户自己拖四角拉正（2026-11-26）
  const [deskewOpen, setDeskewOpen] = useState(false);
  // 拍完的提示：picked=已自动选最清晰的一张；blur=有点糊，建议重拍
  const [shotHint, setShotHint] = useState<"" | "picked" | "blur">("");
  // 本地质量预检提示（过暗/空白/太小；模糊由 shotHint 负责）
  const [revision,setRevision]=useState(0)
  const [motion,setMotion]=useState("");
  const [dimPreview, setDimPreview] = useState(false);
  const [qualityHint, setQualityHint] = useState("");
  // 自动拉正是否命中：false 时明确告诉用户"点拉正手动对齐"，别再静默
  const [shotWarped, setShotWarped] = useState<boolean | null>(null);
  const [step, setStep] = useState<Step>("camera");
  const freshRead=useRef(false);
  const [reading, setReading] = useState(false);
  // 读题可能卡在模型/网络上：必须能取消，并把已用时间亮出来（对齐粘贴弹窗）。
  const [readElapsed, setReadElapsed] = useState(0);
  const readRunRef = useRef(0);
  const readAbortRef = useRef<AbortController | null>(null);
  const [readError, setReadError] = useState<string>("");
  const [sessionId, setSessionId] = useState<string>("");
  const [problems, setProblems] = useState<HomeworkProblem[]>([]);
  /** 本次是框选单题读（results 头部文案不能再写"整页识别到…"） */
  const [singleRead, setSingleRead] = useState(false);
  const [bandPrompt, setBandPrompt] = useState<{
    detected: string;
    current: TutorProfile | null;
    matching: TutorProfile[];
    sid: string;
    box: boolean;
    problems: HomeworkProblem[];
  } | null>(null);
  const [bandBusy, setBandBusy] = useState(false);
  const [reviewIndex,setReviewIndex] = useState<number|null>(null);
  const [explainingId, setExplainingId] = useState<string>("");
  /** 点缩略图放大看原题图（2026-12-08）。 */
  const [previewIndex, setPreviewIndex] = useState<number | null>(null);

  const cameraRun = useRef(0);
  const stopStream = useCallback(() => {
    cameraRun.current += 1;
    if (videoRef.current) videoRef.current.srcObject = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

  const startStream = useCallback(
    async (id: string) => {
      setState("starting");
      stopStream();
      const run = cameraRun.current;
      setRectifying(false);
      // 统一走 lib/camera.ts 的 openCameraStream（2026-11-21 高拍仪修复）：
      // max 硬约束逐级降档，避免 S1086L 首档 3264×2448 Mjpeg 在 WebView2
      // 协商失败（"无法播放媒体"黑屏）。旧实现 ideal 软约束拦不住首档。
      let stream: MediaStream;
      try {
        const opened = await openCameraStream(id || undefined);
        stream = opened.stream;
        if (run !== cameraRun.current) {
          stream.getTracks().forEach(track => track.stop());
          return;
        }
        setDevices(opened.devices);
        logSeedEvent("camera.devices", { count: opened.devices.length });
        const actualId = opened.deviceId || "";
        if (actualId && actualId !== id) {
          setDeviceId(actualId);
          browserStorage.writeRaw("local", CAMERA_DEVICE_KEY, actualId);
        }
      } catch (err) {
        if (run !== cameraRun.current) return;
        const kind = err instanceof CameraOpenError ? err.code : "unknown";
        if (kind !== "denied") {
          const list = await navigator.mediaDevices?.enumerateDevices?.().catch(() => []);
          if (run !== cameraRun.current) return;
          setDevices((list || []).filter(d => d.kind === "videoinput"));
        }
        setState(kind === "denied" ? "denied" : "unavailable");
        return;
      }
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => undefined);
      }
      if (run === cameraRun.current) setState("ready");
    },
    [stopStream],
  );

  // 打开即启动；关闭即释放摄像头（确保灯灭）
  useEffect(() => {
    if (!open) {
      stopStream();
      setShot(null);
      setPageUrl("");
      setRotation(0);
      setStep("camera");
      setProblems([]);
      setSessionId("");
      setReadError("");
      setReadElapsed(0);
      setSingleRead(false);
      setExplainingId("");
      setBandPrompt(null);
      setBandBusy(false);
      setReading(false);
      setPreviewIndex(null);
      autoReadRef.current = null;
      // 关弹窗时中断挂起的读题请求，别让它空跑（并发槽/计费都省下来）。
      readRunRef.current += 1;
      readAbortRef.current?.abort();
      readAbortRef.current = null;
      return;
    }
    if (initialImage?.dataUrl) {
      // 上传的整页图片直接自动切题（2026-12-08）：不再让用户先框选或猜
      // 「读整页 / 读这道题」。读题结果出来后在列表里选题型即可。
      stopStream();
      setShot({ url: initialImage.dataUrl, dataUrl: initialImage.dataUrl, id: Date.now() });
      setStep("results");
      setReading(true);
      setProblems([]);
      setSessionId("");
      setReadError("");
      setSingleRead(false);
      logSeedEvent("camera.open", { requireReading, uploaded: true, autoRead: true });
      return;
    }
    const preferred =
      browserStorage.readRaw("local", CAMERA_DEVICE_KEY) ||
      devices.find((d) => d.deviceId)?.deviceId ||
      "";
    setDeviceId(preferred);
    logSeedEvent("camera.open", { requireReading });
    void startStream(preferred);
    return stopStream;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialImage?.dataUrl]);

  const switchDevice = useCallback(
    (id: string) => {
      setDeviceId(id);
      browserStorage.writeRaw("local", CAMERA_DEVICE_KEY, id);
      setShot(null);
      setPageUrl("");
      void startStream(id);
    },
    [startStream],
  );

  /** 把当前帧（按 rotation）画到离屏画布并返回 data URL */
  /** 回到实时取景并重新拉起摄像头；不能只 setStep("camera")——
   *  此时 video 元素是重新挂载的，旧 MediaStream 不会自动接上，表现为“黑屏 + 拍摄没反应”。 */
  const retake = useCallback(() => {
    setShotHint("");
    setQualityHint("");
    setShotWarped(null);
    setShot(null);
    setPageUrl("");
    setStep("camera");
    setProblems([]);
    setReadError("");
    void startStream(deviceId);
  }, [deviceId, startStream]);

  // 拍照后/进入框选/读题结果时释放摄像头（灯灭）；回实时取景时由 retake 重新拉起。
  useEffect(() => {
    if (!open) return;
    if (step !== "camera" || shot) stopStream();
  }, [open, step, shot, stopStream]);

  // video 元素在 shot 清空后重新挂载，把仍然存活的 stream 接回去。
  useEffect(() => {
    if (!open || step !== "camera" || shot) return;
    const video = videoRef.current;
    const stream = streamRef.current;
    if (video && stream && video.srcObject !== stream) {
      video.srcObject = stream;
      void video.play().catch(() => undefined);
    }
  }, [open, step, shot]);

  useEffect(() => {
    if (!open || step !== "camera" || shot || state !== "ready") return;
    const canvas = document.createElement("canvas");
    setMotion("")
    setDimPreview(false)
    const watch=new PageWatch()
    canvas.width = 96;
    canvas.height = 72;
    const ctx = canvas.getContext("2d", {willReadFrequently:true});
    if (!ctx) return;
    const timer = window.setInterval(() => {
      const v = videoRef.current;
      if (!v || v.readyState < 2) return;
      if(document.hidden)return
      ctx.drawImage(v, 0, 0, 96, 72);
      const rgba=ctx.getImageData(0,0,96,72).data
      const gray=new Uint8Array(96*72)
      for(let i=0;i<gray.length;i++)gray[i]=(rgba[4*i]+2*rgba[4*i+1]+rgba[4*i+2])/4
      setMotion(watch.push(gray))
      setRevision(watch.revision)
      const pixels = ctx.getImageData(40, 28, 16, 16).data;
      let sum = 0;
      for (let i=0; i<pixels.length; i+=4) sum += pixels[i]*0.3 + pixels[i+1]*0.6 + pixels[i+2]*0.1;
      setDimPreview(sum / 256 < 105);
    }, 250);
    return () => window.clearInterval(timer);
  }, [open, step, shot, state, deviceId, rotation]);

  const grabFrame = useCallback((): { canvas: HTMLCanvasElement; dataUrl: string } | null => {
    const video = videoRef.current;
    if (!video || !video.videoWidth || !video.videoHeight || video.readyState < 2) return null;
    const rot = ((rotation % 360) + 360) % 360;
    const w = video.videoWidth;
    const h = video.videoHeight;
    const swap = rot === 90 || rot === 270;
    const canvas = document.createElement("canvas");
    canvas.width = swap ? h : w;
    canvas.height = swap ? w : h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((rot * Math.PI) / 180);
    ctx.drawImage(video, -w / 2, -h / 2);
    // 读题上传前收敛到长边上限（2026-12-10）：摄像头按 2560x1920 取帧，
    // 原样转 JPEG 0.92 约 1.5MB，base64 后再胀 33%——这是首屏 5 秒里
    // 最大的一段，而后端读题本身只要 2.2 秒。
    const fit = fitReadSize(canvas.width, canvas.height);
    let output = canvas;
    if (fit.width !== canvas.width || fit.height !== canvas.height) {
      const scaled = document.createElement("canvas");
      scaled.width = fit.width;
      scaled.height = fit.height;
      const sctx = scaled.getContext("2d");
      if (sctx) {
        sctx.imageSmoothingEnabled = true;
        sctx.imageSmoothingQuality = "high";
        sctx.drawImage(canvas, 0, 0, fit.width, fit.height);
        output = scaled;
      }
    }
    return {
      canvas: output,
      dataUrl: output.toDataURL("image/jpeg", READ_JPEG_QUALITY),
    };
  }, [rotation]);

  const handleShutter = useCallback(async () => {
    // 连拍 3 帧、本地选最清晰的一张：糊一张就白等一次读题（对标拍搜的做法）。
    const run = cameraRun.current;
    setRectifying(true);
    try {
      const frames: Array<{ dataUrl: string; score: number }> = [];
      for (let i = 0; i < 3; i += 1) {
        if (run !== cameraRun.current) return;
        const frame = grabFrame();
        if (frame) frames.push({ dataUrl: frame.dataUrl, score: frameSharpness(frame.canvas) });
        if (i < 2) await new Promise((resolve) => window.setTimeout(resolve, 160));
      }
      if (!frames.length) {
        // 空帧不再静默（2026-12-09 a11y）：点了快门没反应会让学生反复按。
        setReadError("没有捕捉到画面，请确认镜头已就绪（灯光图标亮起）再拍。");
        return;
      }
      const best = frames.reduce((a, b) => (b.score > a.score ? b : a));
      logSeedEvent("camera.capture", {
        bytes: Math.round(best.dataUrl.length / 1024),
        frames: frames.length,
        sharpness: Math.round(best.score),
      });
      setShotHint(best.score < BLUR_HINT_THRESHOLD ? "blur" : "picked");
      const fixed = await correctPageImage(best.dataUrl);
      if (run !== cameraRun.current) return;
      setShotWarped(fixed.corrected);
      const quality = await preflightImage(fixed.imageDataUrl).catch(() => null);
      if (run !== cameraRun.current) return;
      setQualityHint(quality ? preflightHint(quality) : "");
      setShot({ url: fixed.imageDataUrl, dataUrl: fixed.imageDataUrl, id: Date.now() });
    } finally {
      if (run === cameraRun.current) setRectifying(false);
    }
  }, [grabFrame]);

  const attachShot = useCallback(() => {
    if (!shot) return;
    // 用 RegExp 构造而非正则字面量：Tailwind v4 的源码扫描器不解析代码，
    // 它会把这条正则的字符类当成类名，往 globals.css 写出非法声明
    // （`-: T;`），整个样式表编译失败 → 全站 500。字符类只能以字符串形态出现。
    const stamp = new Date().toISOString().replace(/\D/g, "").slice(0, 14);
    const blob = dataUrlToBlob(shot.dataUrl);
    if (!blob) return;
    onCapture(new File([blob], `camera-${stamp}.jpg`, { type: "image/jpeg" }));
    onClose();
  }, [onCapture, onClose, shot]);

  const finishRead = useCallback(
    (sid: string, box: boolean, probs: HomeworkProblem[]) => {
      // 一律留在结果页（2026-12-09）。旧实现里「拍照 + 整页」会直接跳去
      // /tutor/canvas，而「导入」留在列表——同一页纸两种结局：一个落到
      // 陌生画布上找不着北，一个原地就能选题。学生无从预测，家长更懵。
      // 现在统一停在卡片列表，想进画布有显式入口。
      setReviewIndex(null);
      setProblems(probs);
      setStep("results");
      // 2026-12-10 反转：整页切出多题时不再停在这份列表，直接进原卷画布。
      // 这份列表与画布里的题目卡是同一件事（同一份 bbox、同一组讲法按钮），
      // 中间多一层选择等于让学生多看一屏、多点一次；而画布本来就是"这张卷
      // 长什么样"的答案。只切出一道题（自己框一道）时不跳——那时列表就是终点。
      // 注意：这里**不按 requireReading 分流**。画布与弹窗用的是同一份
      // INSTANT_SOLVE_MODES（当前为全量五种讲法），画布还能按
      // bbox 裁题图，讲法一条不少。早先据「提示模式要回聊天里继续」加了例外,
      // 结果提示模式下导入试卷永远停在列表——正是学生最常走的路径。
      if (!box && sid && probs.length > 1 && !missingNumbers(probs).length && probs.every(p => bbox1000(p.bbox))) {
        onClose();
        router.push(
          scopedUrl(`/tutor/canvas?sid=${encodeURIComponent(sid)}&fresh=1`),
        );
      }
    },
    [onClose, router],
  );

  const readShot = useCallback(
    async (dataUrl: string, box: NormalizedBox | null, force=false) => {
      // runId 递增：取消或新一轮读题后，旧请求的迟到结果一律丢弃。
      readRunRef.current += 1;
      const runId = readRunRef.current;
      const controller = new AbortController();
      readAbortRef.current = controller;
      const started = Date.now();
      logSeedEvent("read.start", { focus: Boolean(box), requireReading });
      // 先离开裁剪层：读题期间不能还停留在框选画面里，用户会以为没提交。
      // 传进来的 dataUrl 永远是整页原图（框选时也是），卡片定位靠它。
      setPageUrl(dataUrl);
      setStep("results");
      setReading(true);
      setReadElapsed(0);
      setReadError("");
      setSingleRead(Boolean(box));
      try {
        let sid = sessionId;
        if (!sid) {
          sid = await createHomeworkSession();
          setSessionId(sid);
        }
        const res: HomeworkReadResult = await readHomeworkPage({
          refresh:force || freshRead.current,
          imageDataUrl: dataUrl,
          focusBox: box,
          sessionId: sid,
          signal: controller.signal,
        });
        if (runId !== readRunRef.current) return;
        if (!res.ok) {
          if (res.kind === "aborted") return;
          logSeedEvent("read.error", {
            ms: Date.now() - started,
            errorKind: (res as { error_kind?: string }).error_kind || "",
            message: (res.error || "").slice(0, 60),
          });
          setReadError(res.error || t("Reading failed. Retake the photo and try again."));
          return;
        }
        if (!res.problems?.length) {
          logSeedEvent("read.empty", { ms: Date.now() - started });
          setReadError("没有识别到题目，请把这一页拍清楚、光线均匀一些再试。");
          return;
        }
        if (!box && res.image?.space === "corrected" && res.image.url?.startsWith("data:image/")) {
          setPageUrl(res.image.url);
        }
        logSeedEvent("read.success", {
          ms: Date.now() - started,
          problems: res.problems.length,
          cached: Boolean((res as { cached?: boolean }).cached),
        });
        // 用试卷抬头命名会话，画布/试题集/历史里都能认出是哪张卷。
        // 读题模型没给标题时，退回第一道题题干（单题框选时保留“单题·”）。
        if (sid) {
          const paperTitle = cleanPaperTitle(res.paper_title || "");
          const firstText = cleanPaperTitle(res.problems?.[0]?.question_text || "");
          const fallback = firstText ? (box ? `单题·${firstText.slice(0, 28)}` : firstText.slice(0, 28)) : "";
          const title = (paperTitle || fallback).trim();
          if (title) {
            await renameHomeworkSession(sid, title.slice(0, 40)).catch(() => false);
          }
        }
        // 卷头学段与当前档案不一致：先让用户决定存到哪个档案。
        const probs = res.problems ?? [];
        const detected = String(res.paper_grade_band || "").trim();
        if (detected && sid) {
          const payload = await fetchProfiles().catch(() => null);
          const current =
            payload?.profiles.find((p) => p.id === getActiveChildId()) ||
            payload?.profiles.find((p) => p.id === payload.activeId) ||
            null;
          if (current && detected !== current.grade_band) {
            const matching = payload?.profiles.filter((p) => p.grade_band === detected) ?? [];
            if (matching.length) {
              setBandPrompt({
                detected,
                current,
                matching,
                sid,
                box: Boolean(box),
                problems: probs,
              });
              return;
            }
          }
        }
        finishRead(sid, Boolean(box), probs);
      } catch {
        if (runId !== readRunRef.current) return;
        logSeedEvent("read.error", { ms: Date.now() - started, message: "exception" });
        setReadError(t("Reading failed. Retake the photo and try again."));
      } finally {
        if (readAbortRef.current === controller) readAbortRef.current = null;
        setReading(false);
      }
    },
    [finishRead, requireReading, sessionId, t],
  );

  // 读题等待反馈：计时器只在 reading 时走；起点由 readShot 重置。
  useEffect(() => {
    if (!reading) return;
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setReadElapsed(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [reading]);

  // 取消读题：停掉等待、复位 reading；挂起请求 abort 后其结果会被 runId 丢弃。
  const cancelRead = useCallback(() => {
    readRunRef.current += 1;
    readAbortRef.current?.abort();
    readAbortRef.current = null;
    setReading(false);
    setReadElapsed(0);
    setReadError("已取消读题，可点「重新识别」再试。");
  }, []);

  // 上传图片打开即自动读整页：一次请求切出所有题，结果列表直接可用。
  // readShot 的引用会随 sessionId 变化，靠 autoReadRef 去重，保证只读一次。
  useEffect(() => {
    const dataUrl = initialImage?.dataUrl;
    if (!open || !dataUrl) return;
    if (autoReadRef.current === dataUrl) return;
    autoReadRef.current = dataUrl;
    void readShot(dataUrl, null);
  }, [open, initialImage?.dataUrl, readShot]);

  // 拍完直接整页读题（2026-12-09）：不再问「读整页 / 选一道题」。
  // 上传路径早就这么做了，两条入口必须一致——同一页纸不该因为「拍进来」
  // 还是「导入进来」拿到两套流程。学生进门时最不知道自己想要什么：
  // 这页有几道题、我只想解哪道，都得切完才知道，前置选择纯属为难人。
  // 没有 onExplain 的宿主（作业页）只要一张附件，读题纯属浪费一次调用。
  useEffect(() => {
    if (!open || !onExplain) return;
    if (step !== "camera" || !shot) return;
    const key = `shot:${shot.id}`;
    if (autoReadRef.current === key) return;
    autoReadRef.current = key;
    void readShot(shot.dataUrl, null);
  }, [open, onExplain, step, shot, readShot]);

  const explainProblem = useCallback(
    async (problem: HomeworkProblem, mode: SolveModeId = "deep_solve") => {
      if (!onExplain || !shot) return;
      const run = readRunRef.current;
      setExplainingId(problem.id);
      const source = pageUrl || shot.dataUrl;
      const image = !singleRead && problem.bbox
        ? await cropProblemImage(source, problem.bbox, 1400, problem.figure_bbox, problems.length > 1 ? 0 : undefined)
        : singleRead ? shot.dataUrl : source;
      if (run !== readRunRef.current) return;
      if (!image) {
        setExplainingId("");
        setReadError("裁图失败，请重新框选。");
        return;
      }
      logSeedEvent("camera.explain", { hasProblem: Boolean(problem.question_text), capability: mode });
      // 动画/视频要等 1-3 分钟：交接前先把预期讲清楚。文案与 startSolveInChat
      // 同源（lib/solve-modes 的 SOLVE_MODE_NOTICES），全应用只有一种说法。
      const notice = SOLVE_MODE_NOTICES[mode];
      if (notice) notify(notice, { durationMs: 7000 });
      // 提示词只从 lib/solve-modes 取一份；引导模式（guided）由宿主据此开启
      // hintMode，之后仍能“再提示一步”。
      const prompt = buildSolvePrompt(mode, { text: problemPromptText(problem), imageDataUrl: image });
      onExplain({
        text: prompt,
        prompt,
        questionText: problem.question_text,
        imageDataUrl: image,
        sessionId,
        problem,
        capability: mode,
      });
      onClose();
    },
    [onExplain, sessionId, shot, pageUrl, singleRead, problems.length],
  );

  const stayInCurrentProfile = useCallback(() => {
    const pending = bandPrompt;
    setBandPrompt(null);
    if (pending) finishRead(pending.sid, pending.box, pending.problems);
  }, [bandPrompt, finishRead]);

  const moveToProfile = useCallback(
    async (profile: TutorProfile) => {
      if (!bandPrompt || bandBusy) return;
      setBandBusy(true);
      const moved = await moveHomeworkSession(bandPrompt.sid, profile.id);
      if (!moved.ok) {
        setReadError(moved.error || "试卷迁移失败，请重试");
        setBandPrompt(null);
        setBandBusy(false);
        setStep("results");
        return;
      }
      await activateProfile(profile.id);
      const pending = bandPrompt;
      setBandPrompt(null);
      setBandBusy(false);
      finishRead(pending.sid, pending.box, pending.problems);
    },
    [bandBusy, bandPrompt, finishRead],
  );

  if (!open) return null;

  const label =
    state === "denied"
      ? t("Camera permission was denied. Allow camera access for this app in Windows settings, then reopen.")
      : state === "unavailable"
        ? t("No camera is available. Connect a document camera or webcam and try again.")
        : null;

  // 拍完那一刻已经不在这里做选择：读题由上面的 effect 自动发起。
  // 这里只留「仅当附件」——需要原件进聊天、不走读题时的逃生口。
  const shotActions = !requireReading ? (
    <button
      type="button"
      onClick={attachShot}
      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
    >
      <FileUp size={14} strokeWidth={1.9} />
      {t("Use photo")}
    </button>
  ) : null;

  // 拍摄/框选是“拍纸”场景：窗口应当竖高、窄宽，而不是 880px 的扁窗口。
  // 宽度跟视口高度绑定（48vh），避免小屏上 max-height 把 3:4 取景区压回横向。
  const portraitCapture = step === "camera";
  const wideCropper = step === "cropper";

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center bg-black/70 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={initialImage ? "上传试卷" : t("Camera capture")}
      onClick={() => {
        // 读题中防误关：点遮罩不关弹窗，读题结果出来再走（对齐粘贴弹窗）。
        if (reading) return;
        onClose();
      }}
    >
      <div
        className={`relative flex max-h-[94vh] w-full flex-col overflow-hidden rounded-2xl bg-[var(--popover)] shadow-2xl ${
          wideCropper
            ? "h-[min(92vh,900px)] max-w-[min(1120px,94vw)]"
            : portraitCapture
              ? "max-w-[min(720px,92vw)]"
              : "max-w-[820px]"
        }`}
        onClick={(e) => e.stopPropagation()}
      >
        <ReadCachePanel fresh={freshRead} disabled={reading}/>
        <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-2.5">
          <div className="flex items-center gap-2 text-[14px] font-medium">
            <Camera size={16} strokeWidth={1.8} />
            {initialImage ? "上传试卷" : t("Camera capture")}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
            aria-label={t("Close")}
          >
            <X size={16} strokeWidth={2} />
          </button>
        </div>

        {/* 固定媒体区并裁剪：竖拍照片若按原始比例撑高，会把底部的
            「读整页 / 截题读题」按钮顶出弹窗（2026-11-26 真机）。 */}
        {step === "camera" || step === "cropper" ? (
          <div
            className={`relative min-h-0 w-full overflow-hidden ${
              step === "camera"
                ? "aspect-[3/4] max-h-[78vh] bg-black"
                : "flex-1 bg-[var(--background)] p-2"
            }`}
          >
            {step === "camera" ? (
              shot ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={shot.url}
                  alt={t("Captured photo preview")}
                  className="absolute inset-0 h-full w-full object-contain"
                />
              ) : (
                <>
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  className="absolute inset-0 h-full w-full object-contain"
                  style={{ transform: 'rotate(' + rotation + 'deg) scale(' + (rotation % 180 ? 0.75 : 1) + ')' }}
                />
                {state==="ready" && <StudyCoach key={JSON.stringify([deviceId,rotation,getActiveChildId()])} camera activity={revision}
                 blocked={dimPreview||!motion||motion.includes("移动中")||motion.includes("静止")||motion.includes("检测画面")}
                 tip="先圈出要求的量，再看看已有的条件。想检查写过的步骤，可以手动拍照读题。"/>}
                {state === "ready" && <span role="status" className="pointer-events-none absolute inset-x-2 bottom-2 rounded-lg bg-black/70 px-3 py-2 text-center text-xs text-white">
                  {dimPreview ? "光线偏暗，请补光并避开阴影" : motion || "请让题号、图形和最后一行选项全部入镜"}
                </span>}
                </>
              )
            ) : (
              <ShotCropper
                key={shot!.id}
                src={shot!.dataUrl}
                alt={t("Captured page")}
                fill
                hideWhole
                confirmLabel="就讲这一道"
                onConfirm={(box, cropped) => {
                    // 框选读题：送读的必须是【整页原图 + 归一化框】，服务端只裁一次。
                    // 2026-11-23 真机修复：旧实现把裁好的题图和"相对整页"的框一起送读，
                    // 服务端 _crop_for_focus 会再按同一个框裁第二次——模型只看到题图里
                    // 一条 ~120px 高的横带（第 17 题只剩 (1)），转写缺行、还抄错数字
                    // （3/4 → -1/4、解析式 → f'(x) 的解）。
                    // 裁图只用于本弹窗预览与"去对话讲解"的附件，不进读题请求；
                    // 裁图失败时同样按"整页 + 框"送读，服务端照样能裁。
                    const pageDataUrl = shot!.dataUrl;
                    if (cropped) {
                      setShot({ url: cropped, dataUrl: cropped, id: Date.now() });
                    }
                    void readShot(pageDataUrl, box);
                  }}
                />
            )}

            {step === "camera" && state !== "ready" && !shot && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-center text-[13px] text-white/85">
                {state === "starting" ? (
                  <>
                    <Camera size={22} className="animate-pulse" />
                    {t("Starting camera…")}
                  </>
                ) : (
                  <>
                    <VideoOff size={22} />
                    <p className="max-w-[420px] px-6 leading-relaxed">{label}</p>
                    {/* 2026-11-21：相机启动失败给显式重试入口（此前只有灰字+禁用快门） */}
                    <button
                      type="button"
                      onClick={() => void startStream(deviceId)}
                      className="mt-1 inline-flex h-8 items-center gap-1.5 rounded-lg border border-white/40 bg-white/10 px-3 text-[12px] font-medium text-white transition-colors hover:bg-white/20"
                    >
                      <RefreshCw size={13} />
                      重新尝试
                    </button>
                  </>
                )}
              </div>
            )}

            {/* 取景引导框（2026-11-21）：虚线四角，提示把整页/题目放进取景范围 */}
            {step === "camera" && state === "ready" && !shot && (
              <div aria-hidden className="pointer-events-none absolute inset-6">
                <span className="absolute left-0 top-0 h-5 w-5 rounded-tl border-l-2 border-t-2 border-white/70" />
                <span className="absolute right-0 top-0 h-5 w-5 rounded-tr border-r-2 border-t-2 border-white/70" />
                <span className="absolute bottom-0 left-0 h-5 w-5 rounded-bl border-b-2 border-l-2 border-white/70" />
                <span className="absolute bottom-0 right-0 h-5 w-5 rounded-br border-b-2 border-r-2 border-white/70" />
              </div>
            )}
          </div>
        ) : null}

        {step === "results" || reading ? (
          <div className="max-h-[52vh] overflow-y-auto px-4 py-3">
            {reading ? (
              <div className="flex flex-col items-center gap-2 py-8 text-[13.5px] text-[var(--muted-foreground)]">
                <div className="flex items-center gap-2">
                  <Loader2 size={16} className="animate-spin" />
                  {t("Reading the page… this usually takes a few seconds")}
                </div>
                {/* 读题可能卡几十秒：3 秒后亮出已用时间，并给一个取消入口（对齐粘贴弹窗）。 */}
                {readElapsed >= 3 ? (
                  <>
                    <span className="text-[12px]">识别中 · {readElapsed}s</span>
                    <button
                      type="button"
                      onClick={cancelRead}
                      className="inline-flex h-7 items-center rounded-lg border border-[var(--border)] px-2.5 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
                    >
                      取消
                    </button>
                  </>
                ) : null}
              </div>
            ) : null}
            {readError ? (
              <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3 text-[13px] text-red-600">
                {readError}
              </div>
            ) : null}
            {!reading && !readError && problems.length === 0 ? (
              <p className="py-6 text-center text-[13px] text-[var(--muted-foreground)]">
                {t("No problems were recognized on this page.")}
              </p>
            ) : null}
            {!reading && !readError && sessionId && problems.length > 0 ? (
              <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--muted)]/35 px-3 py-2">
                <span className="min-w-0 flex-1 text-[11.5px] text-[var(--muted-foreground)]">
                  {singleRead
                    ? "认出这道题了，选一种讲法开始。"
                    : `切出 ${problems.length} 道题，点你想讲的那一道。`}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    const sid = sessionId;
                    onClose();
                    window.location.assign(
                      scopedUrl(`/tutor/canvas?sid=${encodeURIComponent(sid)}`),
                    );
                  }}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[11.5px] text-[var(--muted-foreground)] hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
                >
                  <LayoutDashboard size={12} strokeWidth={2} /> 在原卷上写
                </button>
              </div>
            ) : null}
            {!reading && !singleRead && problems.some(p => !bbox1000(p.bbox)) && (
              <p role="status" className="mb-2 text-sm text-amber-700">部分题目未定位。建议先点「自己框一道」，避免附上整页。</p>
            )}
            {!singleRead && missingNumbers(problems).length>0 && <p role="status" className="mb-2 text-sm text-amber-700">
              题号不连续，请核对第 {missingNumbers(problems).join("、")} 题。若漏题，可点「自己框一道」。
            </p>}
            {problems.map((p, index) => {
              const conf = typeof p.confidence === "number" ? p.confidence : null;
              const kps = problemKpLabels(p);
              return (
                <article
                  key={p.id || index}
                  className="mb-3 flex flex-col gap-2 rounded-xl border border-[var(--border)] p-3 last:mb-0"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
                      {questionLabel(problems,index)}
                      {conf !== null && conf < 0.6
                        ? ` · ${t("low confidence, double-check the text")}`
                        : ""}
                    </span>
                    <span className="text-[11px] text-[var(--muted-foreground)]">
                      {explainingId === p.id ? t("Opening chat…") : ""}
                    </span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Tooltip label="点击放大原题图">
                      <button
                        type="button"
                        onClick={() => setPreviewIndex(index)}
                        className="group relative shrink-0 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--primary)]/50"
                        aria-label={`放大${questionLabel(problems,index)}图片`}
                      >
                        <ProblemThumb
                          image={pageUrl || shot?.dataUrl || ""}
                          bbox={p.bbox}
                          className="h-14 w-20"
                        />
                        <span className="pointer-events-none absolute bottom-0.5 right-0.5 rounded bg-white/90 p-0.5 text-[var(--muted-foreground)] shadow-sm">
                          <Maximize2 size={10} strokeWidth={2} />
                        </span>
                      </button>
                    </Tooltip>
                    <div className="min-w-0 flex-1 text-[13.5px] leading-relaxed">
                      <RichInlineMarkdown content={p.question_text} />{(pageUrl || shot?.dataUrl) && <RegionLesson key={String(shot?.id)+"-"+p.id} src={pageUrl || shot?.dataUrl || ""} question={p.question_text} cues={p.teaching_cues} bbox={singleRead?null:p.bbox}/>}
                    </div>
                  </div>
                  <WorkReview key={String(shot?.id)+"-"+p.id+p.question_text+(p.answer_text||"")} problem={p}/>
                  {kps.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {kps.map((k) => (
                        <span
                          key={k}
                          className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]"
                        >
                          {k}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  {reviewIndex===index ? <QuestionReview problem={p} image={pageUrl || shot?.dataUrl || ""}
                    exact={problems.length>1} onCancel={()=>setReviewIndex(null)}
                    onApply={next=>{setProblems(prev=>prev.map(item=>item===p?next:item));setReviewIndex(null);}}/>
                    : <button type="button" disabled={reviewIndex!==null || Boolean(explainingId)} onClick={()=>setReviewIndex(index)}
                      className="lt-btn lt-btn-soft lt-btn-sm self-start">核对题干和选项</button>}
                  <div className="pt-1">
                    <SolveModePicker
                      variant="row"
                      modes={INSTANT_SOLVE_MODES}
                      disabled={Boolean(explainingId) || reviewIndex!==null}
                      onSelect={(mode) => explainProblem(p, mode)}
                    />
                  </div>
                </article>
              );
            })}
          </div>
        ) : null}

        {step === "camera" && !shot ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] px-4 py-2.5">
            <CameraDevicePicker
              devices={devices}
              deviceId={deviceId}
              starting={state === "starting"}
              disabled={state === "starting" || rectifying}
              onChange={switchDevice}
            />

            <button
              type="button"
              onClick={() => setRotation((r) => (r + 270) % 360)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[13px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
              aria-label={t("Rotate 90° counterclockwise")}
            >
              <RotateCw size={15} strokeWidth={1.8} className="-scale-x-100" />
              {rotation === 0 ? t("Rotate") : `${rotation}°`}
            </button>

            <span className="flex-1" />
            {readError ? (
              <span className="max-w-[46ch] truncate text-[12px] text-red-600" role="alert">{readError}</span>
            ) : null}
            <button
              type="button"
              onClick={() => void handleShutter()}
              disabled={state !== "ready" || rectifying}
              className="inline-flex h-9 items-center gap-2 rounded-full bg-[var(--primary)] px-4 text-[13.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
            >
              {rectifying ? <Loader2 size={16} className="animate-spin" /> : <Camera size={16} strokeWidth={2} />}
              {rectifying ? "拉正中…" : t("Capture")}
            </button>
          </div>
        ) : null}

        {step === "camera" && shot ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] px-4 py-2.5">
            {shotHint ? (
              <span
                className={`w-full text-[11px] ${
                  shotHint === "blur" ? "text-[var(--lt-amber)]" : "text-[var(--muted-foreground)]"
                }`}
              >
                {shotWarped === false
                  ? `${shotHint === "blur" ? "这张有点糊；" : ""}没自动找到纸边，点「拉正」把四个角拖到卷子角上`
                  : shotHint === "blur"
                    ? "这张有点糊，建议重拍（也可以继续用）"
                    : "已自动选最清晰的一张"}
              </span>
            ) : null}
            {qualityHint ? (
              <span className="w-full text-[11px] text-[var(--lt-amber)]" role="status">
                {qualityHint}
              </span>
            ) : null}
            <button
              type="button"
              onClick={retake}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
            >
              <X size={14} strokeWidth={2} />
              {t("Retake")}
            </button>
            <button
              type="button"
              onClick={() => setDeskewOpen(true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
            >
              <ScanLine size={14} strokeWidth={1.9} />
              拉正
            </button>
            <span className="flex-1" />
            {shotActions}
          </div>
        ) : null}

        {step === "cropper" ? (
          <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-4 py-2.5">
            <button
              type="button"
              onClick={() => setDeskewOpen(true)}
              className="mr-auto inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
            >
              <ScanLine size={14} strokeWidth={1.9} />
              拉正
            </button>
            {initialImage ? (
              <>
                {problems.length > 0 ? (
                  <button
                    type="button"
                    onClick={() => setStep("results")}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
                  >
                    <ListOrdered size={14} strokeWidth={1.9} />
                    返回题目列表
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={attachShot}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
                >
                  <FileUp size={14} strokeWidth={1.9} />
                  仅作为附件
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setStep("camera");
                  setReadError("");
                }}
                className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
              >
                {t("Back")}
              </button>
            )}
          </div>
        ) : null}

        {deskewOpen && shot ? (
          <div className="absolute inset-0 z-30 flex flex-col bg-[var(--popover)]">
            <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-2.5">
              <span className="text-[13.5px] font-medium">拉正这张照片</span>
              <button
                type="button"
                onClick={() => setDeskewOpen(false)}
                className="rounded-lg p-1.5 text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55"
                aria-label="关闭拉正"
              >
                <X size={15} strokeWidth={2} />
              </button>
            </div>
            <div className="lt-scroll min-h-0 flex-1 overflow-y-auto p-4">
              <PageDeskew
                src={pageUrl || shot.dataUrl}
                onApply={(next) => {
                  setShot({ url: next, dataUrl: next, id: Date.now() });
                  setDeskewOpen(false);
                }}
              />
            </div>
          </div>
        ) : null}

        {step === "results" && !reading ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] px-4 py-2.5">
            <button
              type="button"
              onClick={() => {
                if (initialImage) {
                  onClose();
                  return;
                }
                retake();
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
            >
              {initialImage ? <FileUp size={14} strokeWidth={1.9} /> : <Camera size={14} strokeWidth={1.9} />}
              {initialImage ? "换一张" : t("Retake")}
            </button>
            {!reading && (pageUrl || shot) ? (
              <button
                type="button"
                onClick={() => {
                  setReadError("");
                  if (pageUrl) setShot({url:pageUrl, dataUrl:pageUrl, id:Date.now()});
                  setStep("cropper");
                }}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
              >
                <Crop size={14} strokeWidth={1.9} />
                自己框一道
              </button>
            ) : null}
            <span className="flex-1" />
            {readError || problems.length === 0 ? (
              <button
                type="button"
                onClick={() => {
                  autoReadRef.current = null;
                  // 重新识别必须送整页原图：框选确认后 shot 已被换成裁出的题图，
                  // 拿它当“整页”送读只会重复读那半道题；pageUrl 始终是整页。
                  const page = pageUrl || shot?.dataUrl || "";
                  if (page) void readShot(page, null, true);
                }}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
              >
                <RotateCw size={14} strokeWidth={1.9} />
                重新识别
              </button>
            ) : null}
            <button
              type="button"
              onClick={onClose}
              className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] px-3 text-[13px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
            >
              关闭
            </button>
          </div>
        ) : null}
      </div>
      {previewIndex !== null && problems[previewIndex] ? (
        <ProblemImagePreview
          image={pageUrl || shot?.dataUrl || ""}
          exact={problems.length>1}
          bbox={problems[previewIndex].bbox}
          figureBBox={problems[previewIndex].figure_bbox}
          label={`题目 ${previewIndex + 1}`}
          onClose={() => setPreviewIndex(null)}
        />
      ) : null}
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

/** Decode a data URL (base64) into a Blob without touching network fetch. */
function dataUrlToBlob(dataUrl: string): Blob | null {
  const match = /^data:([^;,]+)?(;base64)?,(.*)$/.exec(dataUrl);
  if (!match) return null;
  const mime = match[1] || "application/octet-stream";
  try {
    if (!match[2]) {
      const text = decodeURIComponent(match[3]);
      return new Blob([text], { type: mime });
    }
    const binary = atob(match[3]);
    const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
    return new Blob([bytes], { type: mime });
  } catch {
    return null;
  }
}
