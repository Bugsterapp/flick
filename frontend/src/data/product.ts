export const PRODUCT = {
  name: 'Bugster',
  domain: 'bugster.dev',
  tagline: 'AI that watches every PostHog session replay automatically',
  description:
    'Bugster connects to PostHog and analyzes every session replay using AI. It catches silent errors, broken flows, UX friction, copy confusion, rage clicks, and funnel drop-off patterns — then reports them to Slack and Linear before users ever complain.',
  ctaUrl: 'https://bugster.dev/',
  ctaLabel: 'TRY FOR FREE',
  trialCopy: 'First 500 sessions free. No credit card required.',
  entryPrice: '$100/month',
  setupTime: '10 minutes',
  integrations: ['PostHog', 'Slack', 'Linear', 'Jira'],
  icp: {
    companyStage: 'Seed to Series B B2B SaaS (web)',
    teamSize: '10–200 employees, engineering team of 5+',
    buyerPersonas: [
      'Engineering Manager / Head of Engineering',
      'Senior Engineer / Tech Lead',
      'CTO / Technical Founder',
    ],
    painPoints: [
      'Pays for PostHog session replay but watches less than 5% of sessions',
      'No dedicated QA team or minimal QA that cannot keep up',
      'Bugs discovered reactively through user reports',
      'Silent errors that never throw exceptions',
      'Manual replay review is emotionally taxing and time-consuming',
    ],
  },
  competitors: {
    direct: ['Lucent (YC W26)'],
    adjacent: ['Sentry', 'Datadog', 'FullStory', 'LogRocket', 'Amplitude', 'UserJourneys.ai'],
  },
  keyDifferentiators: [
    'AI-first session analysis at startup pricing ($100/mo vs $1,200/mo)',
    'PostHog-native, zero-setup integration via API key in 10 minutes',
    'Pattern intelligence: friction clusters, churn signals, onboarding blockers',
    'Startup-first: owns the Seed–Series A, no-QA, ship-daily segment',
  ],
};
