"use client";

/**
 * Runtime feature flags for LinkTutor's local-only mode.
 *
 * The backend exposes credential-free switches at `/api/system/features`;
 * these can be overridden by `$DEEPTUTOR_HOME/linkey_features.json` or
 * `LINKEY_ENABLE_*` environment variables without rebuilding the web app.
 * Defaults keep knowledge micro-lessons (cloud data) and cloud sharing hidden
 * while preserving the local problem-solving video courseware UI + pipeline.
 */

import { useEffect, useState } from "react";
import { apiFetch, apiUrl } from "@/shared/api/client";

export interface FeatureFlags {
  knowledgeMicroLessons: boolean;
  cloudCoursewareShare: boolean;
  problemVideoLessonUi: boolean;
  problemVideoLessonGeneration: boolean;
  teacherReviewMode: boolean;
  subjectPlaybooks: boolean;
  tutorPracticeCenter: boolean;
  tutorLearningPlan: boolean;
  tutorBooks: boolean;
  tutorReadingCenter: boolean;
  tutorWriting: boolean;
  tutorAudioReview: boolean;
  tutorExperiments: boolean;
  tutorMaterials: boolean;
}

export const DEFAULT_FEATURE_FLAGS: FeatureFlags = {
  knowledgeMicroLessons: false,
  cloudCoursewareShare: false,
  problemVideoLessonUi: true,
  problemVideoLessonGeneration: true,
  teacherReviewMode: false,
  subjectPlaybooks: true,
  tutorPracticeCenter: true,
  tutorLearningPlan: true,
  // 复习书/协作写作暂时下线；代码与数据保留，后续可按需单独开启。
  tutorBooks: false,
  tutorReadingCenter: true,
  tutorWriting: false,
  tutorAudioReview: true,
  // 做实验栏目暂时下线；代码与资产保留，待云端教研内容链路恢复后再开启。
  tutorExperiments: false,
  // 资料架暂时下线；接口与已上传数据保留，后续需要时可单独开启。
  tutorMaterials: false,
};

type WireFlags = {
  features?: Partial<{
    knowledge_micro_lessons: boolean;
    cloud_courseware_share: boolean;
    problem_video_lesson_ui: boolean;
    problem_video_lesson_generation: boolean;
    teacher_review_mode: boolean;
    subject_playbooks: boolean;
    tutor_practice_center: boolean;
    tutor_learning_plan: boolean;
    tutor_books: boolean;
    tutor_reading_center: boolean;
    tutor_writing: boolean;
    tutor_audio_review: boolean;
    tutor_experiments: boolean;
    tutor_materials: boolean;
  }>;
};

let cachedFlags: FeatureFlags | null = null;
let inflight: Promise<FeatureFlags> | null = null;

export function parseFeatureFlags(payload: unknown): FeatureFlags {
  const wire = (payload && typeof payload === "object" ? payload : {}) as WireFlags;
  const raw = wire.features && typeof wire.features === "object" ? wire.features : {};
  const pick = (value: unknown, fallback: boolean): boolean =>
    typeof value === "boolean" ? value : fallback;
  return {
    knowledgeMicroLessons: pick(raw.knowledge_micro_lessons, DEFAULT_FEATURE_FLAGS.knowledgeMicroLessons),
    cloudCoursewareShare: pick(raw.cloud_courseware_share, DEFAULT_FEATURE_FLAGS.cloudCoursewareShare),
    problemVideoLessonUi: pick(raw.problem_video_lesson_ui, DEFAULT_FEATURE_FLAGS.problemVideoLessonUi),
    problemVideoLessonGeneration: pick(
      raw.problem_video_lesson_generation,
      DEFAULT_FEATURE_FLAGS.problemVideoLessonGeneration,
    ),
    teacherReviewMode: pick(raw.teacher_review_mode, DEFAULT_FEATURE_FLAGS.teacherReviewMode),
    subjectPlaybooks: pick(raw.subject_playbooks, DEFAULT_FEATURE_FLAGS.subjectPlaybooks),
    tutorPracticeCenter: pick(raw.tutor_practice_center, DEFAULT_FEATURE_FLAGS.tutorPracticeCenter),
    tutorLearningPlan: pick(raw.tutor_learning_plan, DEFAULT_FEATURE_FLAGS.tutorLearningPlan),
    tutorBooks: pick(raw.tutor_books, DEFAULT_FEATURE_FLAGS.tutorBooks),
    tutorReadingCenter: pick(raw.tutor_reading_center, DEFAULT_FEATURE_FLAGS.tutorReadingCenter),
    tutorWriting: pick(raw.tutor_writing, DEFAULT_FEATURE_FLAGS.tutorWriting),
    tutorAudioReview: pick(raw.tutor_audio_review, DEFAULT_FEATURE_FLAGS.tutorAudioReview),
    tutorExperiments: pick(raw.tutor_experiments, DEFAULT_FEATURE_FLAGS.tutorExperiments),
    tutorMaterials: pick(raw.tutor_materials, DEFAULT_FEATURE_FLAGS.tutorMaterials),
  };
}

export function setFeatureFlagsForTests(next: Partial<FeatureFlags> | null): void {
  cachedFlags = next ? { ...DEFAULT_FEATURE_FLAGS, ...next } : null;
  inflight = null;
}

async function loadFeatureFlags(): Promise<FeatureFlags> {
  if (cachedFlags) return cachedFlags;
  if (!inflight) {
    inflight = apiFetch(apiUrl("/api/system/features"), { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((payload) => {
        const parsed = parseFeatureFlags(payload);
        cachedFlags = parsed;
        return parsed;
      })
      .catch(() => {
        cachedFlags = DEFAULT_FEATURE_FLAGS;
        return DEFAULT_FEATURE_FLAGS;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

export function useFeatureFlags(): FeatureFlags {
  const [flags, setFlags] = useState<FeatureFlags>(() => cachedFlags || DEFAULT_FEATURE_FLAGS);

  useEffect(() => {
    if (cachedFlags) {
      setFlags(cachedFlags);
      return;
    }
    let alive = true;
    void loadFeatureFlags().then((next) => {
      if (alive) setFlags(next);
    });
    return () => {
      alive = false;
    };
  }, []);

  return flags;
}
