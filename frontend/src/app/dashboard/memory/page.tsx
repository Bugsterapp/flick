"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function MemoryRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/dashboard/context");
  }, [router]);
  return null;
}
