"use client";

import { useEffect } from "react";
import { forgetMember, identifyMember } from "@/lib/analytics";

/**
 * D-39: rendered by the signed-in pages (the workspace layout, onboarding after sign-in). It identifies the person to
 * PostHog by their auth user id and attaches the workspace id, in page memory only, and forgets them when the
 * signed-in page goes away (sign-out, or leaving for a public page). It renders nothing.
 */
export function AnalyticsIdentity({ userId, workspaceId }: { userId: string; workspaceId?: string | null }) {
  useEffect(() => {
    identifyMember(userId, workspaceId);
  }, [userId, workspaceId]);
  useEffect(() => () => void forgetMember(), []);
  return null;
}
