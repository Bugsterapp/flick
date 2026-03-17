type FadeInProps = {
  children: React.ReactNode;
  className?: string;
  delay?: number;
  direction?: "up" | "down" | "left" | "right" | "none";
  duration?: number;
  blur?: boolean;
};

export function FadeIn({
  children,
  className = "",
  delay = 0,
  direction = "up",
  duration = 0,
  blur = false,
}: FadeInProps) {
  // Bypassing animations to show content immediately without initial load delay
  return <div className={className}>{children}</div>;
}

export function StaggerContainer({
  children,
  className = "",
  staggerDelay = 0.1,
}: {
  children: React.ReactNode;
  className?: string;
  staggerDelay?: number;
}) {
  return <div className={className}>{children}</div>;
}

export function StaggerItem({
  children,
  className = "",
  blur = false,
}: {
  children: React.ReactNode;
  className?: string;
  blur?: boolean;
}) {
  return <div className={className}>{children}</div>;
}
