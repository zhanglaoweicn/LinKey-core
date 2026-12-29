"use client";
import { ReviewCache } from "@/components/tutor/CoachPreferences";

/**
 * 本地学习档案上下文（2026-11-18）。
 *
 * 提供当前档案、档案列表与切换/新建/更新操作；同时把 activeId 写进
 * `tutor-profile-api` 的模块变量，供所有学习 API 自动携带 child_id。
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  activateProfile,
  createProfile,
  fetchProfiles,
  setActiveChildId,
  updateProfile,
  type TutorProfile,
} from "@/lib/tutor-profile-api";

const FALLBACK: TutorProfile = {
  id: "default",
  name: "我",
  grade_band: "primary_high",
  family_mode: "hidden",
  textbook_edition: "",
  color: "coral",
  created_at: 0,
  kb_name: "教材库",
};

interface TutorProfileState {
  loading: boolean;
  profiles: TutorProfile[];
  activeId: string;
  activeProfile: TutorProfile;
  refresh: () => Promise<void>;
  activate: (id: string) => Promise<TutorProfile | null>;
  create: (
    name: string,
    gradeBand: string,
    textbookEdition?: string,
  ) => Promise<TutorProfile | null>;
  update: (
    id: string,
    patch: {
      name?: string;
      grade_band?: string;
      family_mode?: "auto" | "direct" | "optional" | "hidden";
    textbook_edition?: string;
      color?: string;
    },
  ) => Promise<TutorProfile | null>;
}

const Context = createContext<TutorProfileState | null>(null);

export function TutorProfileProvider({ children }: { children: ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [profiles, setProfiles] = useState<TutorProfile[]>([FALLBACK]);
  const [activeId, setActiveId] = useState<string>(FALLBACK.id);

  const apply = useCallback((list: TutorProfile[], id: string) => {
    const safeList = list.length > 0 ? list : [FALLBACK];
    const safeId = safeList.some((p) => p.id === id) ? id : safeList[0].id;
    setProfiles(safeList);
    setActiveId(safeId);
    setActiveChildId(safeId);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const data = await fetchProfiles();
      apply(data.profiles, data.activeId);
    } catch {
      apply([FALLBACK], FALLBACK.id);
    } finally {
      setLoading(false);
    }
  }, [apply]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const activate = useCallback(
    async (id: string) => {
      const profile = await activateProfile(id);
      if (profile) apply(profiles.map(p=>p.id===profile.id?profile:p), profile.id);
      return profile;
    },
    [apply, profiles],
  );

  const create = useCallback(
    async (name: string, gradeBand: string, textbookEdition = "") => {
      const profile = await createProfile(name, gradeBand, textbookEdition);
      if (profile) {
        const next = [...profiles, profile];
        apply(next, profile.id);
      }
      return profile;
    },
    [apply, profiles],
  );

  const update = useCallback(
    async (
      id: string,
      patch: {
        name?: string;
        grade_band?: string;
        family_mode?: "auto" | "direct" | "optional" | "hidden";
    textbook_edition?: string;
        color?: string;
      },
    ) => {
      const profile = await updateProfile(id, patch);
      if (profile) {
        apply(
          profiles.map((p) => (p.id === profile.id ? profile : p)),
          activeId,
        );
      }
      return profile;
    },
    [apply, activeId, profiles],
  );

  const value = useMemo<TutorProfileState>(() => {
    const activeProfile = profiles.find((p) => p.id === activeId) || profiles[0] || FALLBACK;
    return {
      loading,
      profiles,
      activeId,
      activeProfile,
      refresh,
      activate,
      create,
      update,
    };
  }, [activate, activeId, create, loading, profiles, refresh, update]);

  // 档案未就绪时不渲染业务页面：否则页面挂载时 API 会先用默认档案
  // 拉一次数据，等 provider 拿到 active_id 后不会自动重取。
  if (loading) {
    return (
      <div className="lk-sync-loading" role="status">
        正在打开学习档案…
      </div>
    );
  }

  return <Context.Provider value={value}><ReviewCache key={value.activeProfile.id} profile={value.activeProfile.id}>{children}</ReviewCache></Context.Provider>;
}

export function useTutorProfile(): TutorProfileState {
  const ctx = useContext(Context);
  if (!ctx) {
    throw new Error("useTutorProfile must be used inside TutorProfileProvider");
  }
  return ctx;
}
