import { Suspense } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { safeNext } from "@/lib/gate";

export default function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; next?: string }>;
}) {
  return (
    <Suspense
      fallback={
        <main className="flex h-dvh items-center justify-center text-sm text-muted-foreground">Opening the lock…</main>
      }
    >
      <LoginForm searchParams={searchParams} />
    </Suspense>
  );
}

async function LoginForm({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; next?: string }>;
}) {
  const params = await searchParams;
  const next = safeNext(params.next || "/");
  const rejected = params.error === "1";

  return (
    <main className="flex h-dvh items-center justify-center bg-background px-6">
      <form action="/api/unlock" method="post" className="w-full max-w-sm space-y-4">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold tracking-tight">This corridor is locked</h1>
          <p className="text-sm text-muted-foreground">
            Enter the password you were given. It opens the map, the KMZ, and the data files.
          </p>
        </div>
        <input type="hidden" name="next" value={next} />
        <Input name="password" type="password" autoComplete="current-password" required aria-label="Password" />
        {rejected ? <p className="text-sm text-destructive">That password does not open this corridor.</p> : null}
        <Button type="submit" className="w-full">
          Open the corridor
        </Button>
      </form>
    </main>
  );
}
