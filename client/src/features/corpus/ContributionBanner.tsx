import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

/** FR-CORP-4 call to action shown on the dashboard (flow 3). */
export function ContributionBanner() {
  return (
    <Card>
      <CardContent className="flex flex-wrap items-center justify-between gap-md">
        <p className="max-w-2xl text-body text-ink">
          Just had a real interview? Upload the questions you remember. Gift 2 weeks of Full Panel
          to a junior.
        </p>
        <Button asChild variant="outline">
          <Link href="/contribute">Contribute questions</Link>
        </Button>
      </CardContent>
    </Card>
  );
}
