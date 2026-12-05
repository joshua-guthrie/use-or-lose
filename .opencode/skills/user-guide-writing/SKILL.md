---
name: user-guide-writing
description: Use when writing or editing user-facing guides, operator manuals, wiki documentation, feature how-tos, or step-by-step tutorials for end users. Applies the User Guide Writing standard (plain language, second person, structured steps, troubleshooting, accessibility) sourced from skillmd.com/michsindlinger/user-guide-writing. Use ONLY for customer-facing documentation tasks.
---

# User Guide Writing Skill

> Source: <https://skillmd.com/skills/michsindlinger/user-guide-writing> (author
> michsindlinger, updated 2026-09-21), adapted for this repository's opencode
> skill format. The Use or Lose operator-manual workflow incorporates this
> standard by reference from `docs/operator-manual-specification.md`.

## Purpose

Write clear, user-facing feature documentation that helps end users understand
and use features effectively. Focuses on "how-to" guides, tutorials, and
feature overviews in accessible language.

## When to activate

- After feature completion and testing
- After UI/UX changes
- When new user workflows are implemented
- When a documentation agent creates or updates user-facing docs

Activation pattern: *when a feature is marked complete and ready for users,
create or update the user guide documentation.*

## Core capabilities

1. **Feature overview writing** — explain what the feature does (not how it
   works internally), highlight key benefits and use cases, identify target
   user personas, set proper expectations.
2. **Step-by-step guides** — break down complex workflows into simple steps;
   use numbered lists for sequential actions; include decision points and
   branching paths; add troubleshooting sections.
3. **Visual documentation** — identify where screenshots would help; suggest
   annotated images for complex UI; create diagrams for process flows.
4. **Accessibility writing** — use plain language (avoid jargon); write at an
   8th-grade reading level; provide alternative-text descriptions; support
   screen-reader compatibility.

## Quality checklist

**Before writing:**
- [ ] Feature fully tested and working
- [ ] User workflows identified
- [ ] Common use cases documented
- [ ] Edge cases and errors known
- [ ] Screenshots/videos available

**Content quality:**
- [ ] Written for the target audience (not developers)
- [ ] Plain language (no unexplained jargon)
- [ ] Includes all necessary steps
- [ ] Has screenshots/visuals where helpful
- [ ] Covers common questions
- [ ] Includes a troubleshooting section

**Structure quality:**
- [ ] Clear hierarchy (H1, H2, H3)
- [ ] Scannable (bullets, numbered lists)
- [ ] Consistent formatting
- [ ] Working links (internal and external)
- [ ] Proper code formatting (if applicable)
- [ ] Version/date information

**Accessibility:**
- [ ] Alt text for all images
- [ ] Descriptive link text (not "click here")
- [ ] Readable font size and sufficient contrast
- [ ] Screen-reader compatible

## Format guidelines

### Writing style

**DO:**
- Use second person ("you") to address users
- Use active voice: "Click Save" not "The Save button should be clicked"
- Use present tense: "the system sends" not "the system will send"
- Be concise and direct
- Use common words over technical terms
- Include context: "Click Save to store your changes"

**DON'T:**
- Use jargon or acronyms without explanation
- Assume prior knowledge
- Write long paragraphs (max 3-4 sentences)
- Use passive voice
- Be vague ("click here" → name the control)

### Structure patterns

- **Headings:** H1 for the main topic, H2 for major sections, H3 for specific
  tasks, H4 for sub-points.
- **Lists:** numbered lists for sequential steps; bullet lists for
  non-sequential items; keep items parallel; start action items with a verb.
- **Emphasis:** **bold** for UI elements (Click **Save**); *italic* for
  emphasis or new terms; `code formatting` for technical terms, file names and
  commands; blockquotes for important notes or warnings.

### Visual elements

- **Screenshots:** show only the relevant portion of the screen; add
  annotations (arrows, highlights, numbers); keep size and style consistent;
  update when the UI changes.
- **Diagrams:** flowcharts for decision trees; sequence diagrams for
  processes; keep simple and uncluttered; include a legend if needed.
- Every image gets a caption by task and state, meaningful alt text, and
  equivalent prose for diagram branches and chart conclusions.

## Templates

### Feature overview

```markdown
# Feature Name

## What is [Feature]?
[Feature] helps you [primary benefit]. Use it to [common use cases].

## Getting Started
1. Navigate to [Menu > Feature]
2. Click "New [Item]"
3. Fill in required fields
4. Click "Save"

## Key Features
- **[Feature 1]** - [Benefit]

## Step-by-Step Guides
### How to [Task]
[Detailed steps...]

## Tips and Best Practices
- [Tip]

## Troubleshooting
**Problem:** [Common issue]
**Solution:** [How to fix]
```

### Step-by-step tutorial

```markdown
# How to [Accomplish Goal]

> Estimated Time: X minutes | Difficulty: Beginner/Intermediate/Advanced

## What You'll Learn
By the end of this guide, you'll be able to:
- [Learning outcome]

## Before You Start
**Prerequisites:** [Requirement 1]
**What You'll Need:** [Item/access 1]

## Step 1: [Initial Setup]
1. Open [application/page]
2. Click [menu item]

**Checkpoint:** Verify you see [specific element] before continuing.

## Step 4: [Verification]
**Success looks like this:**
- [Indicator 1]

## Common Questions
**What if [something goes wrong]?** [Troubleshooting steps]
```

### Quick reference guide

```markdown
# [Feature] Quick Reference

One-page reference for common [feature] tasks.

## Common Actions
| I want to... | Steps |
|--------------|-------|
| [Action 1] | [Menu] → [Option] → [Click Button] |

## Common Error Messages
**"[Error Message]"**
→ Cause: [Why this happens]
→ Fix: [How to resolve]

## Getting Help
**Full Documentation:** [Link]
```

## Best practices

1. **Know your audience** — write for your least technical user
2. **Test instructions** — have someone follow your steps
3. **Update regularly** — review after every feature change
4. **Link generously** — connect related topics
5. **Show, don't tell** — use visuals where possible
6. **Anticipate questions** — include FAQs and troubleshooting
7. **Make it scannable** — headings, lists, and white space
8. **Provide context** — explain why, not just how
9. **Version documentation** — note when docs were last updated
10. **Get feedback** — let users suggest improvements

**Remember:** great documentation helps users succeed independently. Write for
clarity, not completeness.

## Repository application notes

- In this repository, the operator manuals (CLI, Desktop, Android, MCP) are
  produced from `docs/operator-manual-specification.md`. Apply this skill to
  the drafting and the spec's publication checks (its checklist maps to the
  spec's "Publication checks" section).
- Exact UI labels come from the verified build (the app Help files, the CLI
  help output, or an approved screenshot) — never from memory.
- Route visual comparisons to the `image` agent and confirm every capture by
  opening the image immediately after taking it.
- Keep screenshots light-mode, synthetic-data-only, with alt text and captions,
  per the spec's "Visual production and accessibility" section.
