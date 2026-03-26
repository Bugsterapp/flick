"use client";

import { useState } from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  children: React.ReactNode;
  variant?: "primary" | "secondary" | "outline" | "accent";
  size?: "default" | "small" | "large";
  href?: string;
  className?: string;
  disableScramble?: boolean;
};

export function Button({
  children,
  variant = "primary",
  size = "default",
  href,
  className = "",
  disableScramble = false,
  ...props
}: ButtonProps) {
  const originalLabel = typeof children === "string" ? children : "TRY FOR FREE";
  const [displayLabel, setDisplayLabel] = useState(originalLabel);
  const [isAnimating, setIsAnimating] = useState(false);
  
  const specialChars = ['!', '@', '#', '$', '%', '^', '&', '*', '(', ')', '-', '+', '=', '[', ']', '{', '}', '|', '\\', ':', ';', '"', "'", '<', '>', ',', '.', '?', '/'];

  const animateLabel = () => {
    if (isAnimating || typeof children !== "string" || disableScramble) return;
    
    setIsAnimating(true);
    const numVariations = 4;
    let currentVariation = 0;
    
    const cycleAnimation = () => {
      if (currentVariation >= numVariations) {
        revealOriginalLabel();
        return;
      }
      
      const animatedLabel = originalLabel.split('').map(char => {
        if (char === ' ') return char;
        return specialChars[Math.floor(Math.random() * specialChars.length)];
      }).join('');
      
      setDisplayLabel(animatedLabel);
      currentVariation++;
      setTimeout(cycleAnimation, 60);
    };
    
    const revealOriginalLabel = () => {
      let currentIndex = 0;
      
      const revealNextLetter = () => {
        if (currentIndex >= originalLabel.length) {
          setIsAnimating(false);
          return;
        }
        
        const revealedPart = originalLabel.substring(0, currentIndex + 1);
        const randomPart = originalLabel.substring(currentIndex + 1).split('').map(char => {
          if (char === ' ') return char;
          return specialChars[Math.floor(Math.random() * specialChars.length)];
        }).join('');
        
        setDisplayLabel(revealedPart + randomPart);
        currentIndex++;
        
        setTimeout(revealNextLetter, 40);
      };
      
      revealNextLetter();
    };
    
    cycleAnimation();
  };

  const base =
    "inline-flex items-center justify-center font-medium transition-all duration-200 cursor-pointer rounded-[14px] font-mono uppercase text-center leading-[120%] relative";

  const variants = {
    primary:
      "bg-dark-900 text-vanilla-100 border-[1.07px] border-[#050505]",
    secondary:
      "bg-vanilla-100 text-dark-900 border-[1.07px] border-[#050505]",
    outline: 
      "bg-transparent text-dark-900 border-[1.07px] border-[#050505] hover:bg-dark-900/5",
    accent:
      "bg-sky-500 text-white border-[1.07px] border-dark-900/10 hover:bg-sky-400 shadow-sm",
  };

  const sizes = {
    default: "px-6 py-2.5 text-[14px]",
    small: "px-4 py-1.5 text-[13px]",
    large: "px-8 py-3 text-[15px]",
  };

  const classes = cn(base, variants[variant], sizes[size], className);

  if (href) {
    return (
      <Link
        href={href}
        className={classes}
        onMouseEnter={animateLabel}
      >
        {typeof children === "string" ? displayLabel : children}
      </Link>
    );
  }

  return (
    <button
      className={classes}
      onMouseEnter={animateLabel}
      {...props}
    >
      {typeof children === "string" ? displayLabel : children}
    </button>
  );
}
