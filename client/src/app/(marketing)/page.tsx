import Link from "next/link";
import { Button } from "@/components/ui/button";

const PILLARS = [
  {
    title: "A real panel",
    body: "A Technical Lead, an HR Manager and a Stress Tester share one conversation — and interrupt.",
  },
  {
    title: "Ground-truth coding",
    body: "Your code runs against hidden tests. Follow-ups cite the exact failures.",
  },
  {
    title: "X-Ray and Ghost Mode",
    body: "See why every interviewer did what they did, moment by moment.",
  },
] as const;

export default function LandingPage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-content flex-col gap-section px-lg py-section">
      <section className="flex flex-col gap-lg">
        <p className="text-eyebrow text-ink-subtle uppercase">MockOS</p>
        <h1 className="max-w-4xl text-display-md text-ink md:text-display-lg">
          Build a room. Not a chatbot.
        </h1>
        <p className="max-w-2xl text-body-lg text-ink-muted">
          Rehearse placement interviews in a 3D boardroom with three AI interviewers who speak,
          listen, interrupt — and explain themselves afterwards.
        </p>
        <div className="flex gap-sm">
          <Button asChild>
            <Link href="/login">Get started</Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href="/dashboard">Sign in</Link>
          </Button>
        </div>
      </section>
      <section className="grid gap-md md:grid-cols-3">
        {PILLARS.map((p) => (
          <article key={p.title} className="rounded-lg border border-hairline bg-surface-1 p-lg">
            <h2 className="text-card-title text-ink">{p.title}</h2>
            <p className="mt-xs text-body-sm text-ink-muted">{p.body}</p>
          </article>
        ))}
      </section>
    </main>
  );
}
