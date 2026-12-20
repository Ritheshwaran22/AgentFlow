/** Non-secret public demo configuration sourced from NEXT_PUBLIC_* environment variables. */
export const siteConfig = {
  appName: "AgentCore",
  tagline: "Policy-Enforced Customer Operations Platform",
  githubUrl:
    process.env.NEXT_PUBLIC_GITHUB_URL?.trim() ||
    "https://github.com/Ritheshwaran22/AgentFlow",
  projectOwner: process.env.NEXT_PUBLIC_PROJECT_OWNER?.trim() || "",
  contactEmail: process.env.NEXT_PUBLIC_CONTACT_EMAIL?.trim() || "",
  privacyContactEmail:
    process.env.NEXT_PUBLIC_PRIVACY_CONTACT_EMAIL?.trim() ||
    process.env.NEXT_PUBLIC_CONTACT_EMAIL?.trim() ||
    "",
  hostingPlatform: process.env.NEXT_PUBLIC_HOSTING_PROVIDER?.trim() || "",
  databaseHosting: process.env.NEXT_PUBLIC_DATABASE_PROVIDER?.trim() || "",
  effectiveDate:
    process.env.NEXT_PUBLIC_LEGAL_EFFECTIVE_DATE?.trim() || "2026-12-20",
};
