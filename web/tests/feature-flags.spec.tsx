import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SolveModePicker from "@/components/solve/SolveModePicker";
import {
  DEFAULT_FEATURE_FLAGS,
  parseFeatureFlags,
  setFeatureFlagsForTests,
  useFeatureFlags,
} from "@/hooks/useFeatureFlags";

function FlagProbe() {
  const flags = useFeatureFlags();
  return <pre data-testid="flags">{JSON.stringify(flags)}</pre>;
}

afterEach(() => {
  setFeatureFlagsForTests(null);
});

describe("local-only feature flags", () => {
  it("defaults to hidden micro lessons and cloud sharing while keeping local problem courseware UI and generation", () => {
    expect(DEFAULT_FEATURE_FLAGS).toEqual({
      knowledgeMicroLessons: false,
      cloudCoursewareShare: false,
      problemVideoLessonUi: true,
      problemVideoLessonGeneration: true,
      teacherReviewMode: false,
      subjectPlaybooks: true,
      tutorPracticeCenter: true,
      tutorLearningPlan: true,
      tutorBooks: false,
      tutorReadingCenter: true,
      tutorWriting: false,
      tutorAudioReview: true,
      tutorExperiments: false,
      tutorMaterials: false,
    });
  });

  it("maps backend switches and ignores malformed overrides", () => {
    const parsed = parseFeatureFlags({
      features: {
        knowledge_micro_lessons: true,
        cloud_courseware_share: false,
        problem_video_lesson_ui: true,
        problem_video_lesson_generation: false,
        teacher_review_mode: true,
        subject_playbooks: true,
        tutor_practice_center: true,
        tutor_learning_plan: false,
        tutor_books: true,
        tutor_reading_center: true,
        tutor_writing: false,
        tutor_audio_review: true,
        tutor_experiments: true,
        tutor_materials: true,
      },
    });
    expect(parsed).toEqual({
      knowledgeMicroLessons: true,
      cloudCoursewareShare: false,
      problemVideoLessonUi: true,
      problemVideoLessonGeneration: false,
      teacherReviewMode: true,
      subjectPlaybooks: true,
      tutorPracticeCenter: true,
      tutorLearningPlan: false,
      tutorBooks: true,
      tutorReadingCenter: true,
      tutorWriting: false,
      tutorAudioReview: true,
      tutorExperiments: true,
      tutorMaterials: true,
    });
    expect(parseFeatureFlags({ features: { cloud_courseware_share: "yes" } })).toEqual(
      DEFAULT_FEATURE_FLAGS,
    );
  });

  it("hides the video solve mode by default and restores it with the UI switch", () => {
    setFeatureFlagsForTests({ problemVideoLessonUi: false });
    const { unmount } = render(<SolveModePicker onSelect={() => undefined} />);
    expect(screen.queryByRole("button", { name: /视频解题/ })).toBeNull();
    expect(screen.getByRole("button", { name: /画图解题/ })).toBeInTheDocument();
    unmount();

    setFeatureFlagsForTests({ problemVideoLessonUi: true });
    const onSelect = vi.fn();
    render(<SolveModePicker onSelect={onSelect} />);
    const video = screen.getByRole("button", { name: /视频解题/ });
    fireEvent.click(video);
    expect(onSelect).toHaveBeenCalledWith("video_lesson");
  });

  it("serves cached test overrides to hook consumers", () => {
    setFeatureFlagsForTests({ knowledgeMicroLessons: true });
    render(<FlagProbe />);
    expect(screen.getByTestId("flags").textContent).toContain('"knowledgeMicroLessons":true');
    expect(screen.getByTestId("flags").textContent).toContain('"cloudCoursewareShare":false');
  });
});
