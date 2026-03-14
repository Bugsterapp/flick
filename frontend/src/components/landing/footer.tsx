"use client";

import { FadeIn } from "./ui/fade-in";
import { Button } from "./ui/button";

export function Footer() {
  return (
    <footer className="w-full bg-[url('/background_new.svg')] bg-cover bg-center border-t border-dark-900/10 relative overflow-hidden">
      {/* Top Section */}
      <div className="mx-auto max-w-[1400px] py-16 px-6 md:py-20 md:px-10 lg:px-16">
        <FadeIn blur>
          <div className="flex flex-col md:flex-row justify-between items-start gap-12">
            
            {/* Logo Area */}
            <div className="flex flex-col items-start w-[365px] relative">
              <div className="flex items-center gap-2 group mb-6">
                <img src="/flick-logo.svg" alt="Flick Logo" className="h-16 w-auto transition-transform group-hover:scale-105" />
              </div>
            </div>

            {/* Navigation Links */}
            <div className="flex flex-wrap gap-16 md:gap-24 lg:gap-32 font-sans font-light text-dark-900 text-[18px] md:text-[20px] lg:text-[22px] flex-1">
              
              {/* Product */}
              <div className="flex flex-col gap-4">
                <div className="font-bold font-sans text-dark-900 mb-2">Product</div>
                <div className="flex flex-col gap-4">
                  <a href="#how-it-works" className="hover:font-medium transition-all">How it works</a>
                  <a href="#features" className="hover:font-medium transition-all">Features</a>
                  <a href="#pricing" className="hover:font-medium transition-all">Pricing</a>
                  <a href="https://docs.bugster.dev" target="_blank" className="hover:font-medium transition-all">Docs</a>
                </div>
              </div>

              {/* Community */}
              <div className="flex flex-col gap-4">
                <div className="font-bold font-sans text-dark-900 mb-2">Community</div>
                <div className="flex flex-col gap-4">
                  <a href="https://discord.com/invite/fQtsfDmwNA" target="_blank" className="hover:font-medium transition-all">Join Discord</a>
                  <a href="mailto:facundo@bugster.dev" className="hover:font-medium transition-all">Contact Us</a>
                  <a href="https://newsletter.bugster.dev" target="_blank" className="hover:font-medium transition-all">Newsletter</a>
                </div>
              </div>

            </div>

            {/* Illustration Area */}
            <div className="hidden lg:flex relative flex-row w-[365px] max-[1300px]:w-[320px] max-[1200px]:w-[275px] shrink-0 justify-end">
                <img src="/image_11.svg" alt="Bugster mascot illustration" 
                    className="absolute top-[-8px] right-[-70px] w-[282px] h-[311px] z-30 object-contain
                        max-[1300px]:w-[247px] max-[1300px]:h-[272px] max-[1300px]:top-[-13px] max-[1300px]:right-[-61px]
                        max-[1200px]:w-[212px] max-[1200px]:h-[234px] max-[1200px]:top-[-6px] max-[1200px]:right-[-53px]" />
                <img src="/image_3.svg" alt="" 
                    className="absolute top-[-4px] right-[-12px] w-[365px] h-[298px] z-10 object-contain
                        max-[1300px]:w-[320px] max-[1300px]:h-[261px] max-[1300px]:top-[-13px] max-[1300px]:right-[-10px]
                        max-[1200px]:w-[275px] max-[1200px]:h-[224px] max-[1200px]:top-[1px] max-[1200px]:right-[-9px]" />
            </div>

          </div>
        </FadeIn>
      </div>

      {/* Divider */}
      <div className="border-t border-dark-900/10"></div>

      {/* Bottom Section */}
      <div className="mx-auto max-w-[1400px] py-8 px-6 lg:px-16 font-sans text-dark-900 text-[16px] md:text-[18px] font-light">
        <div className="flex flex-col md:flex-row justify-between items-center gap-6">
          
          {/* Legal Links & Copyright */}
          <div className="flex flex-col md:flex-row items-center gap-6 md:gap-10">
            <div>
              &copy; {new Date().getFullYear()} Bugster Inc. All rights reserved.
            </div>
            <div className="flex gap-6">
              <a href="/privacy-policy" className="hover:font-medium transition-all underline underline-offset-4 decoration-dark-900/30">Privacy Policy</a>
              <a href="/terms-of-service" className="hover:font-medium transition-all underline underline-offset-4 decoration-dark-900/30">Terms of Service</a>
            </div>
          </div>

          {/* Social Icons */}
          <div className="flex items-center gap-6">
            <a href="https://www.instagram.com/bugster.dev/" target="_blank" className="hover:-translate-y-1 transition-transform">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="opacity-80 hover:opacity-100"><rect x="2" y="2" width="20" height="20" rx="5" ry="5"></rect><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"></path><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"></line></svg>
            </a>
            <a href="https://x.com/bugsterdev" target="_blank" className="hover:-translate-y-1 transition-transform">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="opacity-80 hover:opacity-100"><path d="M23 3a10.9 10.9 0 0 1-3.14 1.53 4.48 4.48 0 0 0-7.86 3v1A10.66 10.66 0 0 1 3 4s-4 9 5 13a11.64 11.64 0 0 1-7 2c9 5 20 0 20-11.5a4.5 4.5 0 0 0-.08-.83A7.72 7.72 0 0 0 23 3z"></path></svg>
            </a>
            <a href="https://www.linkedin.com/company/bugsterdev" target="_blank" className="hover:-translate-y-1 transition-transform">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="opacity-80 hover:opacity-100"><path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z"></path><rect x="2" y="9" width="4" height="12"></rect><circle cx="4" cy="4" r="2"></circle></svg>
            </a>
          </div>

        </div>
      </div>
    </footer>
  );
}
