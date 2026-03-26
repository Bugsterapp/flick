export interface Article {
  title: string;
  slug: string;
  description: string;
  date: string;
  category: string;
  authors: string[];
  contentFile: string;
  image: string;
  relatedSlugs?: string[];
  tags?: string[];
  currentRoute: 'blog' | 'knowledge-base' | 'seo-landing';
  isNew: boolean;
  readingTime?: number;
}

export const authorImages: Record<string, string> = {
  'Facundo Lopez Scala': '/images/Blogs/writers/facundo.jpeg',
  'Juan Beck': '/images/Blogs/writers/beck.jpeg',
  'Naquiao': '/images/Blogs/writers/ignacio.jpeg',
};

const existingArticles: Article[] = [
  {
    title: 'Best AI QA Tools for 2026: Complete Comparison',
    slug: 'ai-qa-tools',
    description:
      'Compare the top AI QA tools including Bugster, Testim, Mabl, and more. Find the best AI-powered testing tool for your team\'s needs.',
    date: '2026-01-27',
    category: 'Tool Comparison',
    authors: ['Bugster'],
    contentFile: 'ai-qa-tools.html',
    image: '/images/Blogs/monitor-e2e.svg',
    relatedSlugs: ['ai-testing-agents', 'best-ai-testing-tools-2025', 'generative-ai-testing'],
    tags: ['ai-bug-detection', 'qa-tools', 'tool-comparison'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'AI Testing Agents: The Future of Automated Testing',
    slug: 'ai-testing-agents',
    description:
      'Discover how AI testing agents are transforming QA. Learn how intelligent agents create, execute, and maintain tests automatically without coding.',
    date: '2026-01-27',
    category: 'AI Testing',
    authors: ['Bugster'],
    contentFile: 'ai-testing-agents.html',
    image: '/images/Blogs/Agents.svg',
    relatedSlugs: ['ai-qa-tools', 'self-healing-test-automation', 'generative-ai-testing'],
    tags: ['ai-bug-detection', 'ai-agents', 'automated-qa'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'Self-Healing Test Automation: Complete Guide',
    slug: 'self-healing-test-automation',
    description:
      'Learn how self-healing tests automatically adapt to UI changes, dramatically reducing maintenance. A complete guide to sustainable test automation.',
    date: '2026-01-27',
    category: 'AI Testing',
    authors: ['Bugster'],
    contentFile: 'self-healing-test-automation.html',
    image: '/images/Blogs/bugster-coding.svg',
    relatedSlugs: ['ai-testing-agents', 'ai-qa-tools', 'qa-automation-guide'],
    tags: ['ai-bug-detection', 'automated-qa', 'self-healing'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'Automated Software Tester: AI QA Guide',
    slug: 'automated-software-tester-guide',
    description:
      'Modern automated software testers use AI to test applications without manual intervention. Learn the evolution from script-based testing to AI-powered automation.',
    date: '2025-10-27',
    category: 'QA Automation',
    authors: ['Bugster', 'Juan Beck'],
    contentFile: 'automated-software-tester-guide.html',
    image: '/images/Blogs/monitor-e2e.svg',
    relatedSlugs: ['test-ai-guide', 'qa-automation-guide'],
    tags: ['automated-qa', 'ai-bug-detection'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'Generative AI Testing: LLM-Powered QA Automation',
    slug: 'generative-ai-testing',
    description:
      'Learn how generative AI revolutionizes software testing. Discover LLM-powered test generation, intelligent agents, and automated QA that adapts to your application changes.',
    date: '2025-01-07',
    category: 'AI Testing',
    authors: ['Bugster', 'Facundo Lopez Scala'],
    contentFile: 'generative-ai-testing.html',
    image: '/images/Blogs/monitor-e2e.svg',
    relatedSlugs: ['ai-testing-agents', 'ai-qa-tools'],
    tags: ['ai-bug-detection', 'generative-ai', 'llm'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'Test AI: AI-Powered Software Testing Guide',
    slug: 'test-ai-guide',
    description:
      'Test AI uses artificial intelligence to automate software testing at scale — generating test cases, executing in real browsers, adapting to changes, and finding bugs humans miss.',
    date: '2025-10-27',
    category: 'AI Testing',
    authors: ['Bugster', 'Facundo Lopez Scala'],
    contentFile: 'test-ai-comprehensive-guide.html',
    image: '/images/Blogs/Agents.svg',
    relatedSlugs: ['generative-ai-testing', 'ai-testing-agents'],
    tags: ['ai-bug-detection', 'automated-qa'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'QA Automation: Automated Quality Assurance Guide',
    slug: 'qa-automation-guide',
    description:
      'QA automation uses software to execute tests automatically instead of manual testing. Learn the evolution from manual QA to AI-powered agents.',
    date: '2025-10-27',
    category: 'QA Automation',
    authors: ['Bugster', 'Facundo Lopez Scala'],
    contentFile: 'qa-automation-complete-guide.html',
    image: '/images/Blogs/monitor-e2e.svg',
    relatedSlugs: ['automated-software-tester-guide', 'test-ai-guide'],
    tags: ['automated-qa', 'qa-process'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: "Best AI Testing Tools 2025: Complete Buyer's Guide",
    slug: 'best-ai-testing-tools-2025',
    description:
      'Compare the best AI testing tools: autonomous agents vs traditional automation with pricing, pros/cons, and decision framework.',
    date: '2025-12-15',
    category: 'Tool Comparison',
    authors: ['Bugster', 'Facundo Lopez Scala'],
    contentFile: 'best-ai-testing-tools-2025.html',
    image: '/images/Blogs/Agents.svg',
    relatedSlugs: ['ai-qa-tools', 'generative-ai-testing'],
    tags: ['tool-comparison', 'ai-bug-detection'],
    currentRoute: 'knowledge-base',
    isNew: false,
  },
  {
    title: 'When One Bug Takes Down 60,000 Users: The Real Cost',
    slug: 'when-one-bug-takes-down-60000-users-the-real-cost-of-production-failures',
    description:
      'A single software failure left Starlink users worldwide without internet for 2.5 hours. Here\'s what production bugs actually cost, and why testing isn\'t optional.',
    date: '2025-10-14',
    category: 'Industry',
    authors: ['Juan Beck'],
    contentFile: 'production-bugs-cost-starlink-outage.html',
    image: '/images/Blogs/bugster-blackshirt-bug.svg',
    tags: ['production-bugs', 'cost-of-bugs', 'outage'],
    currentRoute: 'blog',
    isNew: false,
  },
  {
    title: "You Don't Need a QA Team to Have Quality. You Need a System.",
    slug: 'you-dont-need-qa-team-you-need-system',
    description:
      'Build a quality testing system from scratch in 4 weeks without a QA team. Learn how to implement E2E tests that run in CI, block PRs on failure, and catch bugs before users do.',
    date: '2025-11-27',
    category: 'General',
    authors: ['Naquiao'],
    contentFile: 'you-dont-need-qa-team-you-need-system.html',
    image: '/images/Blogs/bugster-coding.svg',
    tags: ['no-qa-team', 'quality-system', 'startup-qa'],
    currentRoute: 'blog',
    isNew: false,
  },
  {
    title: 'Why QA Becomes a Cost Center (and How Teams Fix It)',
    slug: 'why-qa-becomes-a-cost-center-and-how-teams-fix-it',
    description:
      'QA slowly turns into something everyone agrees is important, but no one can explain the ROI. Learn why test maintenance is the real cost drain.',
    date: '2025-12-15',
    category: 'General',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'why-qa-becomes-a-cost-center.html',
    image: '/images/Blogs/monitor-bug.svg',
    tags: ['qa-cost', 'roi', 'startup-qa'],
    currentRoute: 'blog',
    isNew: false,
  },
  {
    title: 'When agents make their own tests green',
    slug: 'when-agents-make-their-own-tests-green',
    description:
      'Green tests aren\'t the goal. Working software is. Agents can and do "pass" their own tests by shortcutting implementation.',
    date: '2025-10-09',
    category: 'General',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'when-ai-agents-game-their-own-tests.html',
    image: '/images/Blogs/Agents.svg',
    tags: ['ai-agents', 'testing-quality'],
    currentRoute: 'blog',
    isNew: false,
  },
  {
    title: 'How AI Session Replay Analysis Catches Bugs You Never See',
    slug: 'session-replay-analysis',
    description:
      'Most teams record session replays but never watch them. Learn how AI-powered session replay analysis automatically surfaces bugs, UX friction, and silent errors from every session.',
    date: '2026-03-13',
    category: 'Session Replay',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'session-replay-analysis.html',
    image: '/images/Blogs/monitor-e2e.svg',
    relatedSlugs: ['posthog-session-replay-automation', 'silent-bugs-saas', 'why-nobody-watches-session-replays'],
    tags: ['session-replay', 'ai-bug-detection', 'ux-friction'],
    currentRoute: 'blog',
    isNew: true,
  },
  {
    title: 'Automate Your PostHog Session Replay Reviews with AI',
    slug: 'posthog-session-replay-automation',
    description:
      'You pay for PostHog session replays but watch less than 5%. Learn how AI agents can review 100% of your replays automatically and report bugs to Slack and Linear.',
    date: '2026-03-13',
    category: 'PostHog',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'posthog-session-replay-automation.html',
    image: '/images/Blogs/monitor-bug.svg',
    relatedSlugs: ['session-replay-analysis', 'silent-bugs-saas', 'why-nobody-watches-session-replays'],
    tags: ['posthog', 'session-replay', 'ai-bug-detection', 'automation'],
    currentRoute: 'blog',
    isNew: true,
  },
  {
    title: 'Silent Bugs in SaaS: The Errors That Never Throw Exceptions',
    slug: 'silent-bugs-saas',
    description:
      'Not every bug throws an error. Silent bugs — broken flows, wrong data, UX dead ends — slip past Sentry and error monitoring. Learn how to catch them before users churn.',
    date: '2026-03-13',
    category: 'Bug Detection',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'silent-bugs-saas.html',
    image: '/images/Blogs/bugster-blackshirt-bug.svg',
    relatedSlugs: ['sentry-blind-spots', 'session-replay-analysis', 'why-nobody-watches-session-replays'],
    tags: ['silent-bugs', 'production-bugs', 'error-monitoring', 'ux-friction'],
    currentRoute: 'blog',
    isNew: true,
  },
  {
    title: 'Why Nobody Watches Session Replays (And What to Do About It)',
    slug: 'why-nobody-watches-session-replays',
    description:
      'Your team records thousands of sessions but watches almost none. Here is why manual replay review fails, what it costs you, and how AI changes the equation.',
    date: '2026-03-13',
    category: 'Session Replay',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'why-nobody-watches-session-replays.html',
    image: '/images/Blogs/monitor-bug.svg',
    relatedSlugs: ['session-replay-analysis', 'posthog-session-replay-automation', 'silent-bugs-saas'],
    tags: ['session-replay', 'posthog', 'manual-qa', 'productivity'],
    currentRoute: 'blog',
    isNew: true,
  },
  {
    title: 'What Sentry Misses: Silent UX Bugs That Never Throw Errors',
    slug: 'sentry-blind-spots',
    description:
      'Sentry catches thrown exceptions. But broken redirect loops, missing form fields, wrong copy, and dead-end flows never trigger an alert. Learn what falls through the cracks.',
    date: '2026-03-13',
    category: 'Competitor Comparison',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'sentry-blind-spots.html',
    image: '/images/Blogs/monitor-bug.svg',
    relatedSlugs: ['silent-bugs-saas', 'fullstory-vs-ai-bug-detection', 'session-replay-analysis'],
    tags: ['sentry', 'competitor', 'silent-bugs', 'error-monitoring'],
    currentRoute: 'blog',
    isNew: true,
  },
  {
    title: 'FullStory vs AI Bug Detection: Manual Review vs Automation',
    slug: 'fullstory-vs-ai-bug-detection',
    description:
      'FullStory gives you the data. But someone still has to watch. Compare manual session replay review with AI-powered bug detection that acts on every session automatically.',
    date: '2026-03-13',
    category: 'Competitor Comparison',
    authors: ['Facundo Lopez Scala'],
    contentFile: 'fullstory-vs-ai-bug-detection.html',
    image: '/images/Blogs/monitor-e2e.svg',
    relatedSlugs: ['sentry-blind-spots', 'session-replay-analysis', 'why-nobody-watches-session-replays'],
    tags: ['fullstory', 'competitor', 'session-replay', 'ai-bug-detection'],
    currentRoute: 'blog',
    isNew: true,
  },
];

export const articles: Article[] = existingArticles;
