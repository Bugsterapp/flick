"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Button } from "./ui/button";

type Phase = "idle" | "replaying" | "clicking" | "detected";

function SlackIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" className="shrink-0">
      <path d="M5.042 15.165a2.528 2.528 0 0 1-2.52 2.523A2.528 2.528 0 0 1 0 15.165a2.527 2.527 0 0 1 2.522-2.52h2.52v2.52zm1.271 0a2.527 2.527 0 0 1 2.521-2.52 2.527 2.527 0 0 1 2.521 2.52v6.313A2.528 2.528 0 0 1 8.834 24a2.528 2.528 0 0 1-2.521-2.522v-6.313zM8.834 5.042a2.528 2.528 0 0 1-2.521-2.52A2.528 2.528 0 0 1 8.834 0a2.528 2.528 0 0 1 2.521 2.522v2.52H8.834zm0 1.271a2.528 2.528 0 0 1 2.521 2.521 2.528 2.528 0 0 1-2.521 2.521H2.522A2.528 2.528 0 0 1 0 8.834a2.528 2.528 0 0 1 2.522-2.521h6.312zm10.122 2.521a2.528 2.528 0 0 1 2.522-2.521A2.528 2.528 0 0 1 24 8.834a2.528 2.528 0 0 1-2.522 2.521h-2.522V8.834zm-1.268 0a2.528 2.528 0 0 1-2.523 2.521 2.527 2.527 0 0 1-2.52-2.521V2.522A2.527 2.527 0 0 1 15.165 0a2.528 2.528 0 0 1 2.523 2.522v6.312zm-2.523 10.122a2.528 2.528 0 0 1 2.523 2.522A2.528 2.528 0 0 1 15.165 24a2.527 2.527 0 0 1-2.52-2.522v-2.522h2.52zm0-1.268a2.527 2.527 0 0 1-2.52-2.523 2.526 2.526 0 0 1 2.52-2.52h6.313A2.527 2.527 0 0 1 24 15.165a2.528 2.528 0 0 1-2.522 2.523h-6.313z" fill="#4A154B"/>
    </svg>
  );
}

function LinearIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 100 100" fill="none" className="shrink-0">
      <path d="M1.22541 61.5228c-.18784-.9578.13601-1.9536.86842-2.686l36.6904-36.6904c.7324-.7324 1.7282-1.0563 2.686-.8684 4.4348.8693 8.4742 2.8578 11.7061 5.7846L2.22018 78.0184c-2.1169-3.5179-3.50649-7.4956-3.99477-11.4956zM5.99164 84.2322 84.2322 5.99164c1.3191 1.4932 2.5035 3.10906 3.5385 4.82815L9.56553 89.025c-1.2542-.9978-2.4367-2.0905-3.57389-3.2928zM13.4261 92.4456l78.7952-78.79522c.8172 1.40916 1.5322 2.88359 2.1398 4.41353L17.8397 94.5854c-1.5299-.6076-3.0044-1.3226-4.4136-2.1398zM21.7924 97.7806l76.4532-76.45319c.6677 1.80662 1.1529 3.68736 1.4416 5.62559l-72.2695 72.2695c-1.9382-.2887-3.8189-.7739-5.6253-1.4419zM31.8043 99.6758l66.1976-66.1977c.1527 1.9538.1151 3.9252-.1186 5.8963L37.7006 99.5571c-1.9711.2338-3.9425.2714-5.8963.1187zM42.5976 99.1244l55.6551-55.6551c-.3845 1.7741-.9336 3.5119-1.6436 5.1941L47.7917 97.481c-1.6822.7101-3.4199 1.2592-5.1941 1.6434zM52.2013 95.7994l42.2846-42.2846c-2.9281 6.0962-7.6263 11.2587-13.5737 14.7126L56.048 95.0915c-1.2355.309-2.4965.5222-3.8467.708z" fill="#5E6AD2"/>
    </svg>
  );
}

const WANDER_TIMES = [0, 0.22, 0.48, 0.7, 1];
const CLICK_TIMES = [0, 0.22, 0.45, 0.68, 0.88];

function ProductPreview() {
  const [phase, setPhase] = useState<Phase>("idle");
  const timeoutsRef = useRef<ReturnType<typeof setTimeout>[]>([]);
  const [reducedMotion, setReducedMotion] = useState(false);

  const btnRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{
    btn: { x: number; y: number };
    w: number;
    h: number;
  } | null>(null);

  const measure = useCallback(() => {
    if (!btnRef.current || !bodyRef.current) return;
    const br = btnRef.current.getBoundingClientRect();
    const cr = bodyRef.current.getBoundingClientRect();
    setPos({
      btn: {
        x: br.left + br.width / 2 - cr.left,
        y: br.top + br.height / 2 - cr.top,
      },
      w: cr.width,
      h: cr.height,
    });
  }, []);

  useEffect(() => {
    setReducedMotion(
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measure]);

  useEffect(() => {
    if (reducedMotion) return;

    function runCycle() {
      timeoutsRef.current.forEach(clearTimeout);
      timeoutsRef.current = [];

      const t1 = setTimeout(() => setPhase("replaying"), 800);
      const t2 = setTimeout(() => setPhase("clicking"), 3300);
      const t3 = setTimeout(() => setPhase("detected"), 5800);
      const t4 = setTimeout(() => {
        setPhase("idle");
        const t5 = setTimeout(runCycle, 1200);
        timeoutsRef.current.push(t5);
      }, 9200);

      timeoutsRef.current.push(t1, t2, t3, t4);
    }

    runCycle();

    return () => {
      timeoutsRef.current.forEach(clearTimeout);
    };
  }, [reducedMotion]);

  const showCursor = phase !== "idle" && pos;
  const isDetected = phase === "detected";
  const isClicking = phase === "clicking";

  const btn = pos?.btn ?? { x: 0, y: 0 };
  const bw = pos?.w ?? 1;
  const bh = pos?.h ?? 1;

  const wanderPath = {
    x: [bw * 0.08, bw * 0.08, bw * 0.5, bw * 0.56, btn.x],
    y: [bh * 0.2, bh * 0.45, bh * 0.12, bh * 0.38, btn.y],
  };
  const clickPath = {
    x: [btn.x, btn.x - bw * 0.14, btn.x, btn.x + bw * 0.04, btn.x],
    y: [btn.y, btn.y - bh * 0.12, btn.y, btn.y + bh * 0.06, btn.y],
  };

  return (
    <div className="relative rounded-[24px] border border-dark-900 bg-vanilla-100 shadow-xl overflow-hidden p-2">
      <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-sky-500/20 to-transparent" />
      <div className="rounded-[16px] border border-dark-900/10 bg-white p-2">
        {/* Browser chrome bar */}
        <div className="flex items-center gap-2 border-b border-dark-900/10 pb-3 mb-3 px-2">
          <div className="flex gap-1.5">
            <div className="h-3 w-3 rounded-full bg-dark-900/20" />
            <div className="h-3 w-3 rounded-full bg-dark-900/20" />
            <div className="h-3 w-3 rounded-full bg-dark-900/20" />
          </div>
          <div className="ml-4 h-4 w-48 rounded-sm bg-vanilla-200" />
        </div>

        {/* App body */}
        <div
          ref={bodyRef}
          className="flex gap-4 p-2 h-[280px] md:h-[380px] relative"
        >
          {/* Bugster monitoring overlay */}
          <motion.div
            className="absolute top-3 right-3 z-20 flex items-center gap-1.5 px-2.5 py-1 rounded-full shadow-md border backdrop-blur-sm overflow-visible"
            animate={
              isDetected
                ? {
                    borderColor: "rgba(239,68,68,0.4)",
                    backgroundColor: "rgba(255,255,255,0.95)",
                    boxShadow: "0 2px 12px rgba(239,68,68,0.15)",
                    scale: [1, 1.06, 1],
                  }
                : {
                    borderColor: "rgba(30,37,44,0.08)",
                    backgroundColor: "rgba(255,255,255,0.92)",
                    boxShadow: "0 2px 8px rgba(0,0,0,0.06)",
                    scale: 1,
                  }
            }
            transition={
              isDetected
                ? { duration: 0.5, ease: "easeOut" }
                : { duration: 0.3 }
            }
          >
            {/* Radar rings during monitoring */}
            {!isDetected && (
              <>
                <motion.div
                  className="absolute inset-[-4px] rounded-full border border-green-400/30"
                  animate={{ scale: [1, 2.2], opacity: [0.5, 0] }}
                  transition={{ duration: 2.2, repeat: Infinity, ease: "easeOut" }}
                />
                <motion.div
                  className="absolute inset-[-4px] rounded-full border border-green-400/30"
                  animate={{ scale: [1, 2.2], opacity: [0.5, 0] }}
                  transition={{ duration: 2.2, repeat: Infinity, ease: "easeOut", delay: 1.1 }}
                />
              </>
            )}
            <motion.div
              className="w-1.5 h-1.5 rounded-full shrink-0"
              animate={
                isDetected
                  ? { backgroundColor: "#ef4444" }
                  : { backgroundColor: "#22c55e" }
              }
              transition={{ duration: 0.3 }}
            />
            <span className="text-[9px] font-mono font-semibold text-dark-900/50 leading-none">
              Bugster:
            </span>
            <AnimatePresence mode="wait">
              {isDetected ? (
                <motion.span
                  key="found"
                  className="text-[9px] font-mono font-medium text-red-500 leading-none"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.2 }}
                >
                  Issue detected
                </motion.span>
              ) : (
                <motion.span
                  key="monitoring"
                  className="text-[9px] font-mono font-medium text-dark-900/35 leading-none"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.2 }}
                >
                  Monitoring
                </motion.span>
              )}
            </AnimatePresence>
          </motion.div>

          {/* Sidebar */}
          <div className="hidden md:flex flex-col gap-3 w-48 shrink-0 border-r border-dark-900/10 pr-4">
            <div className="h-6 w-full rounded-sm bg-sky-100" />
            <div className="h-6 w-3/4 rounded-sm bg-vanilla-200" />
            <div className="h-6 w-5/6 rounded-sm bg-vanilla-200" />
            <div className="h-6 w-2/3 rounded-sm bg-vanilla-200" />
          </div>

          {/* Main content */}
          <div className="flex-1 flex flex-col gap-4">
            <div className="shrink-0">
              <div className="h-6 w-1/3 rounded-sm bg-vanilla-200" />
            </div>

            {[0, 1, 2, 3].map((i) => {
              const isBugRow = i === 1;
              return (
                <div
                  key={i}
                  className="flex items-center gap-4 rounded-md border border-dark-900/10 bg-vanilla-100 p-3 flex-1"
                >
                  <div className="h-10 w-10 rounded-md bg-sky-50 border border-dark-900/10 flex items-center justify-center shrink-0">
                    <div className="h-4 w-4 rounded-sm bg-sky-300" />
                  </div>

                  <div className="flex-1 flex flex-col gap-2">
                    <div className="h-4 w-1/2 rounded-sm bg-dark-900/20" />
                    <div className="h-3 w-1/3 rounded-sm bg-vanilla-300" />
                  </div>

                  {isBugRow ? (
                    <motion.div
                      ref={btnRef}
                      className="h-7 px-3 rounded-md bg-sky-500 flex items-center justify-center text-[10px] font-semibold text-white shrink-0"
                      animate={
                        isClicking
                          ? {
                              scale: [
                                1, 0.9, 1,
                                1, 1, 1,
                                1, 0.9, 1,
                                1, 1, 1,
                                1, 0.9, 1,
                                1, 0.98, 1.02, 0.98, 1.02, 1,
                              ],
                              x: [
                                0, 0, 0,
                                0, 0, 0,
                                0, 0, 0,
                                0, 0, 0,
                                0, 0, 0,
                                -3, 3, -2, 2, -1, 0,
                              ],
                            }
                          : { scale: 1, x: 0 }
                      }
                      transition={
                        isClicking
                          ? {
                              duration: 2.5,
                              times: [
                                0, 0.04, 0.08,
                                0.12, 0.22, 0.34,
                                0.38, 0.42, 0.46,
                                0.50, 0.62, 0.72,
                                0.76, 0.80, 0.84,
                                0.87, 0.90, 0.93, 0.96, 0.98, 1,
                              ],
                              ease: "easeOut",
                            }
                          : { duration: 0.3 }
                      }
                    >
                      Submit
                    </motion.div>
                  ) : (
                    <div className="h-6 w-16 rounded-full bg-vanilla-300 shrink-0" />
                  )}
                </div>
              );
            })}
          </div>

          {/* Session replay cursor (dot) */}
          <AnimatePresence>
            {showCursor && (
              <motion.div
                key="cursor"
                className="pointer-events-none absolute z-30"
                style={{ left: 0, top: 0 }}
                initial={{
                  x: wanderPath.x[0],
                  y: wanderPath.y[0],
                  opacity: 0,
                }}
                animate={
                  phase === "replaying"
                    ? { x: wanderPath.x, y: wanderPath.y, opacity: 1 }
                    : phase === "clicking"
                      ? { x: clickPath.x, y: clickPath.y, opacity: 1 }
                      : { x: btn.x, y: btn.y, opacity: 1 }
                }
                exit={{ opacity: 0, transition: { duration: 0.3 } }}
                transition={
                  phase === "replaying"
                    ? {
                        duration: 2.5,
                        times: WANDER_TIMES,
                        ease: "easeInOut",
                        opacity: { duration: 0.3 },
                      }
                    : phase === "clicking"
                      ? {
                          duration: 2.5,
                          times: CLICK_TIMES,
                          ease: "easeInOut",
                        }
                      : { duration: 0 }
                }
              >
                <motion.div
                  className="w-3 h-3 rounded-full bg-sky-500"
                  style={{
                    boxShadow: "0 0 8px rgba(5,139,255,0.5)",
                    marginLeft: -6,
                    marginTop: -6,
                  }}
                />
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {/* Next steps toast */}
      <AnimatePresence>
        {isDetected && (
          <motion.div
            key="toast"
            className="absolute bottom-4 left-1/2 z-20"
            style={{ x: "-50%" }}
            initial={{ y: 32, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 16, opacity: 0, transition: { duration: 0.3 } }}
            transition={{
              duration: 0.4,
              delay: 0.6,
              ease: [0.25, 0.1, 0.25, 1],
            }}
          >
            <div className="flex items-center gap-2 md:gap-3 rounded-xl border border-dark-900/10 bg-white shadow-lg px-3 py-2 md:px-4 md:py-2.5">
              <div className="flex items-center gap-1.5 text-[11px] md:text-[12px] font-medium text-dark-600">
                <SlackIcon />
                <span className="hidden sm:inline">
                  Reported to{" "}
                  <span className="text-dark-900 font-semibold">#bugs</span>
                </span>
                <span className="sm:hidden text-dark-900 font-semibold">#bugs</span>
              </div>
              <div className="w-px h-3 md:h-4 bg-dark-900/10" />
              <div className="flex items-center gap-1.5 text-[11px] md:text-[12px] font-medium text-dark-600">
                <LinearIcon />
                <span className="hidden sm:inline">
                  Issue created:{" "}
                  <span className="text-dark-900 font-semibold">INC-42</span>
                </span>
                <span className="sm:hidden text-dark-900 font-semibold">INC-42</span>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function Hero() {
  return (
    <section className="relative overflow-hidden px-6 pt-24 md:pt-40 flex flex-col items-center pb-12">
      <div className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
        <div className="absolute top-[85%] md:top-[90%] left-0 right-0 h-[1px] bg-dark-900/10 w-full" />
        <img
          src="/Character_2_shadow (1).svg"
          alt=""
          className="absolute bottom-[30%] sm:bottom-[15%] md:bottom-[10%] left-[-10px] sm:left-[-80px] md:left-[-150px] w-[400px] sm:w-[800px] md:w-[1000px] h-auto object-contain mix-blend-multiply opacity-60 sm:opacity-80 md:opacity-100"
          aria-hidden="true"
        />
      </div>

      <div className="mx-auto max-w-[1200px] text-center flex flex-col items-center relative z-10 w-full">
        <div className="flex flex-col items-center animate-hero-text">
          <h1 className="font-mono px-4 mx-auto max-w-4xl text-4xl md:text-5xl lg:text-7xl font-bold leading-[1.1] tracking-tighter text-dark-900">
            Every bug your users hit.
            <br />
            Found automatically.
          </h1>

          <p className="px-4 mx-auto mt-4 md:mt-6 max-w-2xl text-base md:text-xl leading-relaxed text-dark-600 font-medium">
            Automatically analyzes session replays to detect bugs, UX friction,
            and broken flows. Reports land in Slack and Linear ready to fix.
          </p>

          <div className="mt-10 flex flex-col items-center gap-8">
            <Button
              href="/auth/signup"
              size="large"
              variant="accent"
              className="min-w-[200px]"
            >
              Try for free
            </Button>
            <div className="flex items-center gap-3 text-[13px] font-bold uppercase tracking-widest text-dark-400 font-mono">
              <span>Connects with</span>
              <div className="h-px w-8 bg-dark-900/20" />
              <div className="flex items-center gap-4">
                <img
                  src="/posthog_logo.svg"
                  alt="PostHog"
                  className="h-5 opacity-80 mix-blend-multiply"
                  style={{ filter: "brightness(0)" }}
                />
                <img
                  src="/slack_logo.png"
                  alt="Slack"
                  className="h-5 opacity-80 mix-blend-multiply"
                  style={{ filter: "brightness(0)" }}
                />
                <img
                  src="/linearlogo.svg"
                  alt="Linear"
                  className="h-5 opacity-80 mix-blend-multiply"
                  style={{ filter: "brightness(0)" }}
                />
              </div>
            </div>
          </div>
        </div>

        <div className="mt-14 w-full max-w-5xl translate-y-8 md:mt-20 md:translate-y-12 animate-hero-preview">
          <ProductPreview />
        </div>
      </div>
    </section>
  );
}
