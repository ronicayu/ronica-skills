import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;
const base = { "aria-hidden": true, focusable: false } as const;

export const ClockFilled = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="7" fill="currentColor" />
    <path d="M8 4v4.2l2.6 1.6" stroke="var(--surface)" strokeWidth="1.6" fill="none" strokeLinecap="round" />
  </svg>
);
export const ClockHalf = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="6.3" stroke="currentColor" strokeWidth="1.4" fill="none" />
    <path d="M8 1.7A6.3 6.3 0 0 1 8 14.3z" fill="currentColor" />
  </svg>
);
export const ClockEmpty = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="6.3" stroke="currentColor" strokeWidth="1.4" fill="none" />
    <path d="M8 4.5V8l2.2 1.4" stroke="currentColor" strokeWidth="1.4" fill="none" strokeLinecap="round" />
  </svg>
);
export const CircleEmpty = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="6.3" stroke="currentColor" strokeWidth="1.4" fill="none" />
  </svg>
);
export const CheckIcon = (p: P) => (
  <svg width="16" height="16" viewBox="0 0 16 16" {...base} {...p}>
    <path d="M3.5 8.5 6.5 11.5 12.5 4.5" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
export const CheckSmall = (p: P) => (
  <svg width="10" height="10" viewBox="0 0 10 10" {...base} {...p}>
    <path d="M1.5 5.2 4 7.6 8.6 2.6" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
export const ClockWarn = (p: P) => (
  <svg width="16" height="16" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.6" fill="none" />
    <path d="M8 4.8V8l2 1.3" stroke="currentColor" strokeWidth="1.6" fill="none" strokeLinecap="round" />
  </svg>
);
export const TriangleWarn = (p: P) => (
  <svg width="16" height="16" viewBox="0 0 16 16" {...base} {...p}>
    <path d="M8 2 14.5 13.5h-13z" stroke="currentColor" strokeWidth="1.6" fill="none" strokeLinejoin="round" />
    <path d="M8 6.5v3M8 11.3v.2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
  </svg>
);
export const InfoCircle = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="6.3" stroke="currentColor" strokeWidth="1.5" fill="none" />
    <path d="M8 4.8v3.6M8 10.8v.3" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
  </svg>
);
export const Chevron = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <path d="M6 3.5 10.5 8 6 12.5" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" />
  </svg>
);
export const FileIcon = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <path d="M4 1.5h5L12.5 5v9.5h-8.5z" stroke="currentColor" fill="none" strokeWidth="1.3" />
  </svg>
);
export const ArrowIcon = (p: P) => (
  <svg width="14" height="14" viewBox="0 0 16 16" {...base} {...p}>
    <path d="M2 8h12M9 3l5 5-5 5" stroke="currentColor" fill="none" strokeWidth="1.3" />
  </svg>
);
export const LockIcon = (p: P) => (
  <svg width="16" height="16" viewBox="0 0 16 16" {...base} {...p}>
    <rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor" />
    <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" stroke="currentColor" strokeWidth="1.5" fill="none" />
  </svg>
);
export const TriangleSolid = (p: P) => (
  <svg width="12" height="12" viewBox="0 0 16 16" {...base} {...p}>
    <path d="M8 1.5 15 14H1z" fill="currentColor" />
  </svg>
);
export const QuestionDisc = (p: P) => (
  <svg width="12" height="12" viewBox="0 0 16 16" {...base} {...p}>
    <circle cx="8" cy="8" r="7" fill="currentColor" />
    <path d="M6.2 6.3a1.9 1.9 0 1 1 2.7 1.7c-.6.3-.9.7-.9 1.4" stroke="var(--surface)" strokeWidth="1.5" fill="none" strokeLinecap="round" />
    <circle cx="8" cy="11.6" r=".95" fill="var(--surface)" />
  </svg>
);
export const Logo = (p: P) => (
  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" {...base} {...p}>
    <circle cx="3.5" cy="3.5" r="2" fill="currentColor" />
    <circle cx="12.5" cy="8" r="2" fill="currentColor" />
    <circle cx="3.5" cy="12.5" r="2" fill="currentColor" />
    <path d="M5 4.3 11 7.3M5 11.7 11 8.7" stroke="currentColor" strokeWidth="1.4" />
  </svg>
);
export const BigCheck = (p: P) => (
  <svg width="34" height="34" viewBox="0 0 24 24" {...base} {...p}>
    <path d="M5 12.5 10 17l9-10" stroke="currentColor" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
