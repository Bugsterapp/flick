import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn, StaggerContainer, StaggerItem } from "./ui/fade-in";
import { SpotlightCard } from "./ui/spotlight-card";

// Monochromatic minimal SVG logos
const PostHogIcon = () => (
  <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor">
    <path d="M12.0001 0.5C5.64811 0.5 0.5 5.64811 0.5 12.0001C0.5 18.3521 5.64811 23.5002 12.0001 23.5002C18.3521 23.5002 23.5002 18.3521 23.5002 12.0001C23.5002 5.64811 18.3521 0.5 12.0001 0.5ZM17.1853 14.8885L12.0001 17.8824L6.8149 14.8885V8.9008L12.0001 5.9069L17.1853 8.9008V14.8885ZM12.0001 16.5843L7.94054 14.2384V9.5509L12.0001 7.205L16.0597 9.5509V14.2384L12.0001 16.5843Z" />
  </svg>
);

const SlackIcon = () => (
  <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor">
    <path d="M5.042 15.165a2.528 2.528 0 0 1-2.52 2.523A2.528 2.528 0 0 1 0 15.165a2.527 2.527 0 0 1 2.522-2.52h2.52v2.52zM6.313 15.165a2.527 2.527 0 0 1 2.521-2.52 2.527 2.527 0 0 1 2.521 2.52v6.313A2.528 2.528 0 0 1 8.834 24a2.528 2.528 0 0 1-2.521-2.522v-6.313zM8.834 5.042a2.528 2.528 0 0 1-2.521-2.52A2.528 2.528 0 0 1 8.834 0a2.528 2.528 0 0 1 2.521 2.522v2.52H8.834zM8.834 6.313a2.528 2.528 0 0 1 2.521 2.521 2.528 2.528 0 0 1-2.521 2.521H2.522A2.528 2.528 0 0 1 0 8.834a2.528 2.528 0 0 1 2.522-2.521h6.312zM18.956 8.834a2.528 2.528 0 0 1 2.522-2.521A2.528 2.528 0 0 1 24 8.834a2.528 2.528 0 0 1-2.522 2.521h-2.522V8.834zM17.688 8.834a2.528 2.528 0 0 1-2.523 2.521 2.527 2.527 0 0 1-2.52-2.521V2.522A2.527 2.527 0 0 1 15.165 0a2.528 2.528 0 0 1 2.523 2.522v6.312zM15.166 18.956a2.528 2.528 0 0 1 2.523 2.522A2.528 2.528 0 0 1 15.166 24a2.527 2.527 0 0 1-2.523-2.522v-2.522h2.523zM15.166 17.688a2.527 2.527 0 0 1-2.523-2.523 2.526 2.526 0 0 1 2.523-2.52h6.313A2.527 2.527 0 0 1 24 15.165a2.528 2.528 0 0 1-2.522 2.523h-6.312z" />
  </svg>
);

const LinearIcon = () => (
  <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor">
    <path d="M11.9059 0.0827637C5.35246 0.0827637 0.0400391 5.39518 0.0400391 11.9486C0.0400391 18.5021 5.35246 23.8145 11.9059 23.8145C18.4593 23.8145 23.7718 18.5021 23.7718 11.9486C23.7718 5.39518 18.4593 0.0827637 11.9059 0.0827637ZM6.90158 17.7027L17.2699 6.26257C17.3824 6.13854 17.5752 6.12903 17.6992 6.24155C17.8232 6.35407 17.8328 6.54687 17.7202 6.67091L7.35191 18.1111C7.23938 18.2351 7.04659 18.2446 6.92255 18.1321C6.79852 18.0196 6.78901 17.8268 6.90158 17.7027Z" />
  </svg>
);

const EmailIcon = () => (
  <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor">
    <path d="M1.5 8.67v8.58c0 1.51 1.23 2.75 2.75 2.75h15.5c1.52 0 2.75-1.24 2.75-2.75V8.67l-9.15 6.09a2.48 2.48 0 0 1-2.7 0L1.5 8.67zm2.75-4.67c-1.37 0-2.5 1.01-2.71 2.33l9.04 6.02a.98.98 0 0 0 1.08 0l9.04-6.02a2.75 2.75 0 0 0-2.71-2.33H4.25z" />
  </svg>
);

const integrations = [
  { name: "PostHog", description: "Session replays", icon: <img src="/posthog_logo.svg" alt="PostHog logo" loading="lazy" className="h-8 w-8 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} /> },
  { name: "Slack", description: "Bug alerts", icon: <img src="/slack_logo.png" alt="Slack logo" loading="lazy" className="h-8 w-8 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} /> },
  { name: "Linear", description: "Issue tracking", icon: <img src="/linearlogo.svg" alt="Linear logo" loading="lazy" className="h-8 w-8 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} /> },
  { name: "Email", description: "User alerts", icon: <img src="/gmail_logo.png" alt="Gmail logo" loading="lazy" className="h-8 w-8 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} /> },
];

export function Integrations() {
  return (
    <SectionWrapper id="integrations" className="relative">
      <div className="mx-auto max-w-[1200px]">
        <FadeIn blur className="text-center mb-16">
          <p className="font-mono text-xs font-bold uppercase tracking-widest text-sky-500 mb-3">
            Integrations
          </p>
          <h2 className="font-mono text-3xl font-semibold tracking-tight text-dark-900 md:text-4xl">
            Works where you work
          </h2>
        </FadeIn>

        <StaggerContainer
          className="grid grid-cols-2 gap-4 md:grid-cols-4"
          staggerDelay={0.1}
        >
          {integrations.map((integration) => (
            <StaggerItem key={integration.name} blur>
              <SpotlightCard className="flex flex-col items-center p-8 text-center bg-vanilla-100 border-dark-900/10">
                <div className="mb-4 text-dark-900">{integration.icon}</div>
                <h3 className="font-mono text-base font-semibold text-dark-900">
                  {integration.name}
                </h3>
                <p className="mt-1 text-sm font-medium text-dark-600">
                  {integration.description}
                </p>
              </SpotlightCard>
            </StaggerItem>
          ))}
        </StaggerContainer>
      </div>
    </SectionWrapper>
  );
}
