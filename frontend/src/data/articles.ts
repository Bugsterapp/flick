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

const allArticles: Article[] = [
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

export const articles: Article[] = allArticles;
