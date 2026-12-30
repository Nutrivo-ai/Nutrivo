"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/kit";
import type { RejectReason } from "@/lib/admin/staff";

const REASONS: { value: RejectReason; text: string; then: string }[] = [
  { value: "wrong_extraction", text: "The extraction is wrong", then: "The next run extracts it again with your note, up to twice in a row." },
  { value: "not_a_rule", text: "Not a rule, or the wrong article", then: "It is not extracted again from this text." },
];

/** Rejecting says why, because the reason decides whether the next run extracts the target again (app.reject_candidate). */
export function RejectForm({ pending, onReject }: { pending: boolean; onReject: (reason: RejectReason, note: string | null) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<RejectReason | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const note = new FormData(event.currentTarget).get("note");
    if (reason) onReject(reason, typeof note === "string" && note.trim() !== "" ? note.trim() : null);
  }

  if (!open) return <Button variant="secondary" disabled={pending} onClick={() => setOpen(true)}>Reject</Button>;
  return (
    <form data-region="reject" onSubmit={submit} className="w-full border border-rule bg-panel py-[12px] px-[14px] flex flex-col gap-[10px]">
      <fieldset className="m-0 p-0 border-0">
        <legend className="block font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600">Why is it rejected?</legend>
        {REASONS.map((r) => (
          <label key={r.value} className="mt-[6px] flex items-baseline gap-[6px] text-[13px]">
            <input type="radio" name="reason" value={r.value} required checked={reason === r.value} onChange={() => setReason(r.value)} />
            <span>{r.text}. <span className="text-n700">{r.then}</span></span>
          </label>
        ))}
      </fieldset>
      <label className="text-[13px]">
        <span className="block font-mono text-[9.5px] tracking-[0.12em] uppercase text-n600">
          {reason === "wrong_extraction" ? "What is wrong (the next extraction reads this)" : "Note (optional)"}
        </span>
        <textarea name="note" rows={2} maxLength={1000} required={reason === "wrong_extraction"} className="block w-full mt-[4px] border border-n400 rounded-control bg-paper py-[6px] px-[8px] text-[13px] text-ink" />
      </label>
      <div className="flex flex-wrap gap-[8px]">
        <Button type="submit" variant="secondary" disabled={pending}>Reject this candidate</Button>
        <Button type="button" variant="secondary" disabled={pending} onClick={() => setOpen(false)}>Keep it</Button>
      </div>
    </form>
  );
}
