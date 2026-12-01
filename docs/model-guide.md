# Model guide: spend less per task

AI coding cost follows two things: the model tier you call, and how much context each call
carries. This guide shows how to use cheap models for the parts that do not need a strong
model, and keep the expensive model for the hard steps.

The same guide ships as a rule (`rules/workflow/model-guide.mdc`) when you choose the
workflow pack at install time.

## The three tiers

| Tier | Use for | Example tasks |
|---|---|---|
| Cheap (Composer, Haiku-class, Gemini Flash-class) | Intake, search, fetching context, summaries, simple edits, tests, docs | Run `/ctx-context`, summarise a ticket, rename a variable, write a test for a pure function |
| Mid (Sonnet-class, Gemini Pro-class) | Several files, moderate ambiguity, code reading to settle a question | Change a feature across three files, plan an implementation |
| Top (Opus-class) | Unclear design, cross-system contracts, hard debugging, production or security risk | Design a service boundary, chase a race condition, review an auth change |

Model names and prices change. Check [Cursor's pricing page](https://cursor.com/pricing)
for current options before you plan a budget.

## First task on a project

There is no playbook yet, so work as usual on the tier the task needs. When you decide the task
is fully done (testing is optional), type `/ctx-context Capture context` in that chat. The
agent writes what the task taught into the project's playbook. That is what makes the next
task cheaper.

## Every related task after that, step by step

1. **Fetch** (cheap). Start a new chat on a cheap model. `/ctx-context <task> --repo <repo>` returns the matching playbook
   sections with citations. Searching uses no model call, so this step is nearly free.
   The reply ends with `Recommended model for this task: <tier> ...`. Switch to that model in
   the same chat. The fetched sections stay in the chat.
2. **Plan** (mid, or the recommended tier). Give the model the task and the cited sections. Ask for a short plan
   that names the files it will touch.
3. **Build** (mid, or cheap for simple edits). Implement the settled plan.
4. **Escalate only on failure** (top). Move up one tier when the cheaper model fails the same
   step twice, not on the first unclear answer.
5. **Capture** (same chat). When the task is done, run `/ctx-context Capture context` again,
   so the playbook keeps up with what you learned.

## Rules of thumb

- Start cheap. Escalate one tier at a time.
- Implement on a tier below the one that planned the work.
- Keep one task per chat. A long chat re-sends its history on every turn.
- Do not turn on the highest reasoning effort "just in case". It costs more on every call.
- Write the task in one clear message. A vague prompt causes retries, and each retry pays
  for the whole context again.
- Switch context with `/ctx-context` for a new task in the same chat. Start a new chat when
  the old sections no longer matter.

## Why this saves money

- A fetch returns a bounded set of sections (default budget 4,000 tokens), not every rule
  file. The agent reads what it needs.
- The cheap model does the fetch and the routine edits, so the expensive model sees less
  noise and fewer retries.
- Fewer retries means fewer repeated context payments.

## Team habits

- Share the three-tier table with new developers in onboarding.
- Review a week of Cursor usage to see which tasks ran on a top-tier model without need,
  and move them down a tier.
- Keep playbooks short and specific. A well-written section saves more than a larger model.
