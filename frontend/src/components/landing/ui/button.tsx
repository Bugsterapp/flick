import { useState, useEffect } from "react";
import { motion } from "framer-motion";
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
  const [displayLabel, setDisplayLabel] = useState("");
  const [isAnimating, setIsAnimating] = useState(false);
  const originalLabel = typeof children === "string" ? children : "TRY FOR FREE";
  
  // Special characters to use for animation
  const specialChars = ['!', '@', '#', '$', '%', '^', '&', '*', '(', ')', '-', '+', '=', '[', ']', '{', '}', '|', '\\', ':', ';', '"', "'", '<', '>', ',', '.', '?', '/'];

  useEffect(() => {
    setDisplayLabel(originalLabel);
  }, [originalLabel]);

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
      "bg-transparent text-dark-900 border-[1.07px] border-[#050505] opacity-50 hover:opacity-100",
    accent:
      "bg-sky-500 text-[#050505] border-[1.07px] border-[#050505] hover:bg-sky-400",
  };

  const sizes = {
    default: "px-[24px] py-[7.5px] text-[16px]",
    small: "px-[16px] py-[6px] text-[14px]",
    large: "px-[29px] py-[7.5px] text-[20px]",
  };

  const classes = cn(base, variants[variant], sizes[size], className);

  if (href) {
    return (
      <a
        href={href}
        className={classes}
        onMouseEnter={animateLabel}
      >
        {typeof children === "string" ? displayLabel : children}
      </a>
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
