"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { approvalBlocker, latestFor, reviewLabel, type Review } from "@/lib/review";

export type Send = (path: "reviews" | "decision", body: object) => Promise<boolean>;

/** The decision on one claim: shown to everyone, changed by reviewers. */
export function ItemReview({
  itemKey,
  statement,
  review,
  backed,
  writer,
  busy,
  send,
}: {
  itemKey: string;
  statement: string;
  review: Review | undefined;
  backed: boolean; // has at least one supporting quote that checks out
  writer: boolean;
  busy: boolean;
  send: Send;
}) {
  const [draft, setDraft] = useState<string>();
  const decide = (decision: Review["decision"], wording?: string) =>
    send("reviews", { item_key: itemKey, decision, statement: wording });

  return (
    <div className="grid gap-2 border-t pt-2">
      {review && (
        <p className="text-sm font-medium break-words">
          {reviewLabel(review)}
          {review.decision === "edit" && `: “${review.statement}”`}
        </p>
      )}
      {writer && draft === undefined && (
        <div className="flex flex-wrap gap-2">
          {backed && (
            <>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("approve")}>
                Approve AI wording
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => setDraft(review?.statement ?? statement)}
              >
                Reword
              </Button>
            </>
          )}
          <Button size="sm" variant="outline" disabled={busy} onClick={() => decide("reject")}>
            Reject
          </Button>
          {!backed && (
            <p className="self-center text-xs text-muted-foreground">
              No quote supports this, so it can only be rejected.
            </p>
          )}
        </div>
      )}
      {draft !== undefined && (
        <div className="grid gap-2">
          <Label htmlFor={`reword-${itemKey}`}>Your wording</Label>
          <Textarea
            id={`reword-${itemKey}`}
            maxLength={2000}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={busy || !draft.trim() || draft.trim() === statement.trim()}
              onClick={async () => {
                if (await decide("edit", draft)) setDraft(undefined);
              }}
            >
              Save wording
            </Button>
            <Button size="sm" variant="outline" onClick={() => setDraft(undefined)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The decision on the investigation as a whole. */
export function Approval({
  keys,
  reviews,
  outcome,
  revision,
  evidenceLost,
  busy,
  send,
}: {
  evidenceLost: boolean;
  keys: string[];
  reviews: Review[];
  outcome: string | null;
  revision: number;
  busy: boolean;
  send: Send;
}) {
  const [note, setNote] = useState("");
  const blocker = approvalBlocker(keys, reviews, outcome, note, evidenceLost);
  const whole = latestFor(reviews, null);
  const decide = (decision: "approve" | "reject") => send("decision", { decision, note, revision });

  return (
    <div className="grid gap-2">
      {whole && (
        <p className="text-sm break-words">
          Last decision on the whole: {reviewLabel(whole)}
          {whole.note && `. “${whole.note}”`}
        </p>
      )}
      <Label htmlFor="review-note">Note for the report (optional unless asked)</Label>
      <Textarea
        id="review-note"
        maxLength={5000}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {blocker && <p className="text-sm text-muted-foreground">{blocker}</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || !!blocker} onClick={() => decide("approve")}>
          Approve for reporting
        </Button>
        <Button variant="outline" disabled={busy} onClick={() => decide("reject")}>
          Reject the investigation
        </Button>
      </div>
    </div>
  );
}
