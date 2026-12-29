"use client";

import { PlayAudioButton } from "@/components/voice/SpeechButton";

export default function TutorSpeakButton({
  text,
  label = "朗读",
  className = "",
  compact = false,
}: {
  text: string;
  label?: string;
  className?: string;
  compact?: boolean;
}) {
  return <PlayAudioButton key={text} content={text.trim()} autoPlayFresh={false}
    tutorLabel={label} compact={compact}
    className={`lt-btn lt-btn-soft lt-btn-sm ${className}`.trim()} />;
}
