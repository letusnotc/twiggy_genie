import type { Metadata } from "next";
import { Suspense } from "react";

import { Mascot } from "@/components/ds";
import { Tracker } from "@/components/tracker";

export const metadata: Metadata = { title: "Track order · Twiggy" };

export default function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<Mascot name="rider" className="mx-auto mt-24 h-auto w-48" />}>
      <Tracker params={params} />
    </Suspense>
  );
}
