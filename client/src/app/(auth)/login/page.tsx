import { Alert, AlertDescription } from "@/components/ui/alert";
import { LoginScreen } from "@/features/identity";

export const metadata = { title: "Sign in" };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; error?: string }>;
}) {
  const { next, error } = await searchParams;
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-md px-lg">
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>Sign-in didn&apos;t complete. Please try again.</AlertDescription>
        </Alert>
      ) : null}
      <LoginScreen next={next} />
    </main>
  );
}
