"use client";

// T-1112: a job on S-NV2-018 (a report) or the full export card, followed over Realtime through lib/jobs (docs/04
// "Realtime and storage": read once, subscribe, re-read as watch.ts does, "taking longer than usual" after the worker's
// lease). When the job finishes, the server page is read again so the issued report or the ready export shows. Nothing
// is polled while it runs.
import { useRouter } from "next/navigation";
import { useEffect, useMemo } from "react";
import { useJob } from "@/lib/jobs/useJob";
import { createClient } from "@/lib/supabase/client";

export function useRefreshWhenDone(jobId: string | null, area: string): { stalled: boolean } {
  const db = useMemo(() => createClient(), []);
  const router = useRouter();
  const { row, stalled } = useJob(db, jobId ? { id: jobId } : null, { area });
  const status = row?.status;
  useEffect(() => {
    if (status === "succeeded" || status === "failed" || status === "cancelled") router.refresh();
  }, [status, router]);
  return { stalled };
}
