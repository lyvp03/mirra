"use client";

// Following a try-on job (plan C10 rule 5) for S21 and its video.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { useSession } from "@/lib/auth/context";
import { useTryOnApi } from "@/lib/tryon/api";
import { tryOnKey } from "@/lib/tryon/queries";
import type { TryOnJob } from "@/lib/tryon/schemas";

/** Where a run is. `slow`: the stream gave up before the job did (see the history later). */
export type Run =
  | { phase: "idle" }
  | { phase: "starting" }
  | { phase: "running"; job: TryOnJob; status: string }
  | { phase: "done"; job: TryOnJob; cached: boolean }
  | { phase: "failed"; job: TryOnJob | null; code: string }
  | { phase: "slow"; job: TryOnJob };

export const IDLE: Run = { phase: "idle" };

/**
 * Follows a job until it ends, into `setRun`; the returned function stops following (the job
 * itself goes on: closing the box cancels nothing).
 */
export function useJobFollower() {
  const api = useTryOnApi();
  const client = useQueryClient();
  const { user } = useSession();
  const controllers = useRef(new Set<AbortController>());
  useEffect(() => {
    const all = controllers.current;
    return () => all.forEach((controller) => controller.abort());
  }, []);
  return (job: TryOnJob, setRun: (run: Run) => void) => {
    const controller = new AbortController();
    controllers.current.add(controller);
    setRun({ phase: "running", job, status: job.status });
    void api
      .followJob(
        job.id,
        (event) => {
          if (event.type === "status") setRun({ phase: "running", job, status: event.status });
          else if (event.type === "completed") setRun({ phase: "done", job: event.job, cached: false });
          else setRun({ phase: "failed", job, code: event.errorCode ?? "PROVIDER_ERROR" });
        },
        controller.signal,
      )
      .then((end) => {
        if (end === "deadline") setRun({ phase: "slow", job });
        if (end === "refused") setRun({ phase: "failed", job: null, code: "NOT_FOUND" });
        // A result or a refund changes what is left today; a new result joins the history.
        void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "quota") });
        void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "history") });
      })
      .finally(() => controllers.current.delete(controller));
  };
}
