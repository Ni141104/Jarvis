# Project JARVIS --- Product & Technical Context Document

**Document purpose:** Give another AI agent, developer, or technical
collaborator enough context to understand the vision, requirements,
architecture, constraints, and implementation priorities for Project
JARVIS.

**Status:** Product concept / initial technical specification\
**Version:** 0.1\
**Last updated:** 22 November 2026

------------------------------------------------------------------------

## 1. Executive Summary

Project JARVIS is a personal AI operating assistant that coordinates
three areas of the user's life:

1.  **Career Manager** --- discovers and evaluates relevant job
    opportunities.
2.  **Personal Life Manager** --- helps manage schedules, learning,
    diet, routines, reminders, personal notes, and everyday device
    actions.
3.  **Company Work Manager** --- provides a remote interface to approved
    company workflows and development agents, including Jira, company
    Gmail, internal RAG, codebase tools, and Cursor.

The system should be accessible from both:

-   **Nothing Phone (3a) Lite** --- primary mobile interface, quick
    capture, voice interaction, and notifications.
-   **macOS laptop** --- development and execution environment, desktop
    automation, meetings, Cursor, and local tools.

The design preference is a **hybrid architecture**:

-   Cloud workflows continue running when the Mac is closed.
-   A lightweight local macOS agent handles tasks that require access to
    the laptop.
-   The phone acts as a remote interface and notification endpoint.
-   n8n is the initial workflow automation backbone.
-   Specialized agentic frameworks (for example, LangGraph) are
    introduced only when workflows need complex reasoning, stateful
    planning, or multi-step agent coordination.

The project should be useful, inexpensive, modular, privacy-conscious,
and reliable. It should not become a complicated chatbot or a large
multi-agent system before delivering practical value.

------------------------------------------------------------------------

## 2. User Context and Environment

### 2.1 Devices

  -----------------------------------------------------------------------
  Device                              Role
  ----------------------------------- -----------------------------------
  Nothing Phone (3a) Lite             Main personal interface,
                                      notifications, quick capture, voice
                                      commands

  macOS laptop                        Desktop execution, development,
                                      Cursor, local automation, meeting
                                      workflows
  -----------------------------------------------------------------------

The exact Mac model, RAM, macOS version, Nothing OS version, and
available Essential Space integrations must be confirmed before
implementing hardware- or OS-specific features.

### 2.2 Existing tools and subscriptions

-   Cursor is already used for software development and supports
    integrations such as MCP and available agent workflows.
-   Gemini subscription is available and should be used interactively
    where appropriate.
-   ChatGPT is available as an assistant/reasoning option.
-   Google services are relevant, especially Gmail, Calendar, Drive,
    Docs, and Sheets.
-   The user has an existing company RAG engine and company codebase.
-   Company work also uses Jira and company Gmail.
-   LinkedIn sends job-alert emails based on filters configured by the
    user.
-   Telegram is preferred as an inexpensive initial notification
    channel.

**Important subscription distinction:** A Gemini consumer subscription
does not automatically include Gemini API usage, API credits, or
unlimited automated Google Search grounding. The same general
distinction applies to ChatGPT subscriptions and API billing. Check
current product terms, quotas, and pricing before designing unattended
API usage.

------------------------------------------------------------------------

## 3. Product Principles

1.  **One assistant, multiple specialist capabilities.** JARVIS is the
    common interface and coordinator, not one giant agent.
2.  **Automation first, autonomy where useful.** Use deterministic
    workflows for predictable tasks; use agents for tasks requiring
    interpretation, research, planning, or adaptation.
3.  **Use existing platform capabilities.** Prefer Nothing OS, Android,
    macOS, Apple Shortcuts, Google APIs, Cursor, and existing company
    systems before recreating them.
4.  **Cloud plus local execution.** Cloud workflows handle scheduled
    jobs and notifications; the Mac agent handles local computer
    actions.
5.  **Human approval for consequential actions.** Require confirmation
    before sending messages, submitting applications, deleting files,
    changing company data, or executing risky commands.
6.  **Least-privilege access.** Each agent receives only the data and
    tools needed for its task.
7.  **Separate personal, career, and company data.** Company information
    must not leak into personal memory, public services, or unapproved
    AI providers.
8.  **Source-backed research.** Career and company research should show
    evidence, dates, and confidence rather than unsupported scores.
9.  **Low operating cost.** Start with free/local tiers and existing
    subscriptions. Pay only when a capability demonstrably needs it.
10. **Incremental delivery.** Build a useful working system in small
    phases rather than implementing every imagined feature at once.

------------------------------------------------------------------------

## 4. High-Level Functional Scope

### 4.1 Career Manager --- Job Intelligence Agent

**Goal:** Turn LinkedIn job-alert emails into a small, high-quality
daily shortlist, with company research and actionable notifications.

#### Inputs

-   LinkedIn job-alert emails delivered to Gmail.
-   User-defined job filters on LinkedIn.
-   Optional manually shared job links, screenshots, or saved items from
    the phone.

#### Workflow

1.  Monitor Gmail for new LinkedIn job-alert messages.
2.  Identify relevant alert emails.
3.  Extract job title, company, location, experience requirements, job
    description, and application URL.
4.  Normalize records and remove duplicates.
5.  Apply low-cost eligibility filters before using an LLM:
    -   Relevant role/title.
    -   Experience range.
    -   Location and remote/hybrid preference.
    -   Technology/skill relevance.
    -   Fresher/early-career suitability where applicable.
6.  Shortlist approximately **3--5 strong opportunities** from roughly
    **10--15 incoming listings**, depending on quality.
7.  Research shortlisted roles and companies using an approved
    search/research service.
8.  Generate an evidence-backed evaluation.
9.  Store results in a spreadsheet or database.
10. Send high-priority results and a daily digest to Telegram or JARVIS
    notifications.

#### Research dimensions

-   Compensation estimate for the specific role, location, and
    experience level.
-   Whether the salary is disclosed or estimated.
-   Work-life balance and employee sentiment.
-   Typical working hours, where credible evidence exists.
-   Company reputation, stability, and business outlook.
-   Technology stack and engineering practices.
-   Learning and career-growth potential.
-   Work location and remote/hybrid policy.
-   Role responsibilities and match to the user's profile.
-   Application link and date posted, if available.

#### Output format

Each opportunity should include:

-   Company and role.
-   Location and work mode.
-   Experience requirement.
-   Salary range, clearly marked as disclosed or estimated.
-   Work-life balance summary, not just a numeric rating.
-   Technology relevance.
-   Career-growth observations.
-   Overall suitability score with an explanation.
-   Confidence level.
-   Source links and dates.
-   Application URL.
-   Recommended next action.

**Do not fabricate salary or work-life-balance scores.** If evidence is
weak or conflicting, say so. Distinguish employee reviews from verified
facts.

#### Cost strategy

-   Use Gmail API or another permitted Gmail integration.
-   Use n8n or Google Apps Script for scheduling and extraction.
-   Filter and deduplicate before calling paid models.
-   Research only the best 3--5 roles in depth.
-   Use Gemini API with Google Search grounding only if its separate API
    pricing and quotas are acceptable.
-   Do not automate the Gemini consumer website through brittle browser
    scripting or assume the Gemini subscription grants API access.
-   If the zero-additional-cost requirement cannot support automatic
    research, provide a manual Gemini research handoff or use an
    eligible free API tier within its current limits.

#### Notifications

Telegram is the preferred first notification channel because ordinary
bot notifications are generally free. A future native mobile app can use
Firebase Cloud Messaging or another suitable push service.

------------------------------------------------------------------------

### 4.2 Personal Life Manager

**Goal:** Act as a personal assistant manager that helps the user plan
and follow through on daily life, rather than merely answering
questions.

This manager should contain the following capabilities.

#### A. Schedule and task manager

-   Read and manage the user's authorized calendar.
-   Maintain daily and weekly priorities.
-   Create reminders and planned sessions from natural-language
    instructions.
-   Detect schedule conflicts.
-   Help reschedule missed tasks.
-   Provide a morning briefing and end-of-day review.
-   Send timely reminders without overwhelming the user.

Example: \> "I have an interview next Wednesday. Create a preparation
plan around my existing calendar."

Expected behaviour: 1. Understand the deadline and preparation scope. 2.
Check calendar availability. 3. Propose a schedule. 4. Ask for approval
before creating or changing events if needed. 5. Add approved sessions.
6. Track completion and adjust future sessions.

#### B. Learning manager

-   Maintain learning goals, topics, resources, and progress.
-   Track planned versus completed sessions.
-   Recommend the next topic based on the roadmap.
-   Fit learning sessions around work and personal commitments.
-   Reschedule missed sessions sensibly instead of repeatedly sending
    stale reminders.

Known areas of interest may include software engineering, backend
development, AI engineering, system design, DSA, and related career
skills. The user should be able to edit these goals at any time.

#### C. Diet and fitness manager

-   Record meals through text or voice.
-   Maintain a food log and estimate calories/protein where sufficient
    nutrition data exists.
-   Track user-entered weight and fitness progress.
-   Remind the user about planned meals, hydration, and workouts.
-   Summarize consistency and trends.

Nutrition estimates must be presented as estimates. The assistant should
not claim precise nutritional values without reliable quantities and
food data. Health-related recommendations should remain general and
should not replace professional medical advice.

#### D. Personal memory and quick capture

-   Save ideas, notes, tasks, links, and user-approved personal facts.
-   Retrieve previously saved information.
-   Convert captured ideas into reminders or tasks after confirmation.
-   Keep personal memory editable and transparent.
-   Avoid saving sensitive information without a clear need and
    permission.

#### E. Entertainment and everyday device control

Examples: - Open YouTube Music or another supported music app. - Play a
specified playlist or track where the app supports it. - Adjust Mac
volume. - Open a website such as Netflix. - Launch Mac applications. -
Start a focus mode. - Open a project or folder. - Run approved local
shortcuts.

Some actions require local device access. A cloud agent cannot directly
operate the Mac when it is asleep, offline, or its local agent is
unavailable. Streaming services and third-party apps may restrict
automation; use supported APIs, app intents, browser automation, or OS
controls as appropriate.

------------------------------------------------------------------------

### 4.3 Essential Space Integration

**Goal:** Use Nothing Essential Space as a quick-capture and
personal-context source, not assume it is the entire JARVIS assistant.

Potential uses:

-   Capture screenshots of job opportunities, posts, events, or useful
    information.
-   Record voice notes and ideas.
-   Retrieve saved notes or captured context, if a supported integration
    exists.
-   Convert selected captures into JARVIS tasks, learning topics, or
    personal notes.
-   Summarize and classify captured information.

**Critical verification requirement:**

Do not assume that the user's Nothing Phone (3a) Lite currently exposes
Essential Space through MCP or a public API. Support can depend on
device model, Nothing OS version, Essential Space version, rollout
status, and integration availability.

Before implementation: 1. Confirm the installed Nothing OS and Essential
Space versions. 2. Check official Nothing documentation and
device-specific release notes. 3. Verify whether MCP or another
supported export/integration is available on this exact model. 4.
Confirm what data can be read and whether access is read-only. 5. If no
supported integration exists, use user-initiated sharing/export, Android
share intents, or a manual capture flow. Do not rely on private
databases or unsupported reverse engineering.

Essential Space should remain useful on its own even if direct JARVIS
integration is unavailable.

------------------------------------------------------------------------

### 4.4 Company Work Manager

**Goal:** Give the user a secure remote interface to approved company
workflows and development agents.

Existing company resources: - Jira. - Company Gmail. - Internal company
RAG engine. - Company codebase/repositories. - Cursor and its available
integrations/agents.

#### Specialist capabilities

  -----------------------------------------------------------------------
  Capability                          Responsibility
  ----------------------------------- -----------------------------------
  Jira assistant                      Read assigned tickets, statuses,
                                      priorities, due dates, and
                                      permitted updates

  Company email assistant             Summarize relevant company emails
                                      and identify follow-ups

  Company RAG assistant               Retrieve internal technical/product
                                      documentation and cite sources

  Codebase assistant                  Delegate code understanding,
                                      debugging, and development tasks to
                                      approved coding tools

  Meeting assistant                   Support authorized meeting
                                      transcription, question detection,
                                      and RAG-backed answers

  Project status assistant            Summarize approved Jira, code
                                      review, and project signals
  -----------------------------------------------------------------------

#### Cursor integration

-   Continue using Cursor as the primary coding environment.
-   Use supported Cursor Cloud Agent, CLI, API, MCP, or other documented
    integration paths where available.
-   JARVIS should submit approved tasks, track execution status, and
    return results to the phone.
-   Do not assume Cursor can be controlled through an undocumented
    interface.
-   Keep code execution and repository access under company-approved
    permissions.
-   Require confirmation before merging, pushing, deploying, or making
    consequential changes.

#### Meeting intelligence

Potential flow:

1.  User explicitly enables meeting mode for an authorized meeting.
2.  Capture audio/transcription using an approved meeting platform
    integration or permitted local audio path.
3.  Transcribe and identify questions or important discussion points.
4.  Query the company RAG engine with the relevant question and context.
5.  Display a concise suggested answer with internal source references.
6.  Show uncertainty when the RAG result is incomplete.
7.  Keep the user in control of what they say or share.

**Privacy and policy requirements:** - Do not secretly record colleagues
or meetings. - Obtain required participant consent and company
approval. - Respect company rules on recording, transcription, data
retention, and external AI providers. - Do not send confidential company
audio, code, tickets, or documents to consumer AI services without
explicit authorization. - Prefer company-approved models and
infrastructure for confidential content.

------------------------------------------------------------------------

## 5. Architecture Recommendation

### 5.1 Core approach: n8n first, agentic framework when needed

The initial architecture should be **n8n-centric**, with custom code and
agentic frameworks introduced only where they add clear value.

n8n should handle: - Scheduled workflows. - Gmail polling and parsing. -
Calendar checks. - Telegram messages. - Routine notifications. - Data
movement between services. - Simple LLM calls and structured
extraction. - Human approval steps. - Workflow retries and error
handling.

Use LangGraph or another agentic framework when a task needs: -
Multi-step planning. - Stateful conversations or long-running tasks. -
Dynamic tool selection. - Complex branching and recovery. - Multi-agent
coordination. - Human-in-the-loop reasoning. - More precise control than
a visual workflow can comfortably provide.

Do not force every workflow through an autonomous agent.

### 5.2 High-level architecture

``` text
                         PROJECT JARVIS
                               |
                      JARVIS INTERFACE
                    Telegram / Mobile App
                               |
                      CENTRAL API LAYER
                       FastAPI (as needed)
                               |
                 +-------------+-------------+
                 |                           |
           CLOUD AUTOMATION              LOCAL MAC AGENT
                n8n                     macOS execution
                 |                           |
       +---------+---------+          +------+------+
       |         |         |          |             |
     Career   Personal   Company   Shortcuts     Desktop
     workflows workflows workflows AppleScript  Browser
       |         |         |          |             |
       +---------+---------+          +------+------+
                 |                           |
             AI SERVICES                 Cursor / Apps
          Gemini / ChatGPT                Local files
          Approved company AI             OS controls
                 |
          Agentic framework
       (only for complex tasks)
                 |
          Shared data services
      Separate personal/career/company
          storage and permissions
```

### 5.3 Cloud and local responsibilities

**Cloud** - Job-alert processing. - Company research where permitted. -
Daily/weekly briefings. - Calendar and task workflows. - Telegram and
push notifications. - Long-running approved cloud-agent tasks. - Data
storage and workflow scheduling.

**Local macOS agent** - Open and control applications. - Use
AppleScript, Shortcuts, shell commands, and Accessibility APIs. -
Control local audio volume. - Access permitted local files. - Run local
scripts. - Interact with local browser sessions where appropriate. -
Bridge JARVIS to local Cursor or development tools where supported.

The local agent should authenticate securely to the cloud and accept
only explicitly authorized commands.

**Mobile** - Send voice/text commands. - Receive notifications. - View
schedules, job opportunities, and task summaries. - Capture/share
information. - Remotely request approved laptop actions. - Show whether
the Mac is online and available.

### 5.4 n8n hosting

During development, n8n can be run locally or self-hosted. However, a
local n8n instance will not run reliably when the Mac is asleep or
switched off.

For always-on cloud workflows, use: - n8n Cloud, or - A small
self-hosted cloud instance.

Compare actual pricing, execution limits, uptime, backups, and
maintenance burden before choosing. Free hosting may sleep, impose
quotas, or require operational maintenance.

------------------------------------------------------------------------

## 6. Model and Service Responsibilities

Avoid making every model perform every task.

  -----------------------------------------------------------------------
  Service                             Preferred responsibility
  ----------------------------------- -----------------------------------
  Gemini                              Google ecosystem workflows and
                                      research, subject to API access and
                                      cost

  ChatGPT/OpenAI                      Personal reasoning or selected AI
                                      tasks where it provides value

  Cursor                              Professional software development
                                      and coding agents

  Company RAG                         Authoritative retrieval for
                                      internal product and technical
                                      knowledge

  Local models/tools                  Low-cost transcription,
                                      classification, and local
                                      processing where feasible

  n8n                                 Workflow automation and
                                      integrations

  LangGraph                           Complex stateful agent
                                      orchestration when justified
  -----------------------------------------------------------------------

Models should be replaceable. Do not hard-code the whole architecture
around one provider.

For company tasks, use only approved models and endpoints.

------------------------------------------------------------------------

## 7. Data, Memory, and Security Design

### 7.1 Separate data domains

At minimum, keep three logically isolated data domains:

1.  **Personal Vault**
    -   Personal schedule.
    -   Learning goals.
    -   Diet and workout logs.
    -   Personal notes and preferences.
    -   Personal tasks and reminders.
2.  **Career Vault**
    -   Job alerts.
    -   Job applications.
    -   Company research.
    -   Salary evidence.
    -   Interview preparation.
3.  **Company Vault**
    -   Jira data.
    -   Company emails.
    -   Internal RAG results.
    -   Codebase references.
    -   Meeting information.

The central coordinator may route requests but must not grant every
agent unrestricted access to every vault.

### 7.2 Security requirements

-   OAuth for Google services; request minimum necessary scopes.
-   Securely store API keys and refresh tokens.
-   Use encrypted transport.
-   Authenticate phone-to-cloud and Mac-to-cloud connections.
-   Avoid exposing local Mac control ports directly to the public
    internet.
-   Use a secure outbound connection or authenticated relay for remote
    commands.
-   Log actions and tool calls.
-   Provide an emergency stop and revoke-access mechanism.
-   Require approval for destructive, financial, external-communication,
    or company-impacting actions.
-   Keep secrets out of prompts, logs, and model context.
-   Define retention and deletion rules for meeting transcripts and
    company data.

------------------------------------------------------------------------

## 8. Notifications and User Experience

### 8.1 Initial interface

Start with Telegram because it is inexpensive and quick to implement.

Use Telegram for: - Daily briefings. - Job shortlist alerts. - Task
reminders. - Learning reminders. - Important workflow failures. - Remote
commands to JARVIS.

Telegram should not be the permanent data store. Store structured
records in the relevant database or Google Sheet.

### 8.2 Future mobile app

A dedicated mobile application can eventually provide: - Chat/voice
interface. - Today dashboard. - Career dashboard. - Personal schedule
and habits. - Company task status. - Notifications. - Remote Mac
control. - Essential Space capture integration, if supported.

### 8.3 Notification quality

Avoid sending a notification for every minor event.

Prioritize: - Urgent and time-sensitive events. - High-quality job
opportunities. - Schedule conflicts. - Important work updates. -
Reminders that require action.

Provide a morning briefing and a concise end-of-day summary.

------------------------------------------------------------------------

## 9. Initial Workflows to Build

### Workflow 1 --- Job Intelligence

Trigger: New LinkedIn job-alert email.

Steps: 1. Detect email. 2. Extract listings. 3. Normalize and
deduplicate. 4. Apply deterministic filters. 5. Shortlist 3--5 roles. 6.
Research selected companies and roles using an approved source/search
method. 7. Generate evidence-backed evaluation. 8. Store the result. 9.
Send high-priority Telegram notifications. 10. Send daily digest.

### Workflow 2 --- Morning Briefing

Trigger: Scheduled time on weekdays.

Steps: 1. Read today's calendar. 2. Read tasks and planned learning
sessions. 3. Identify conflicts and urgent deadlines. 4. Summarize
priorities. 5. Send one concise briefing.

### Workflow 3 --- Learning Manager

Trigger: User creates or updates a learning goal.

Steps: 1. Store goal and deadline. 2. Break it into milestones. 3. Find
calendar slots. 4. Propose a schedule. 5. Add approved sessions. 6.
Track completion. 7. Adjust future sessions when needed.

### Workflow 4 --- Diet/Food Capture

Trigger: User sends a food log through Telegram or mobile interface.

Steps: 1. Parse food and quantity. 2. Estimate nutrition from a reliable
source or dataset. 3. Store the estimate and confidence. 4. Update daily
totals. 5. Provide a concise summary when requested.

### Workflow 5 --- Essential Space Capture Intake

Trigger: User shares or exports a capture through a supported mechanism.

Steps: 1. Receive image, text, or audio. 2. Extract content. 3. Classify
as task, idea, reference, event, or job. 4. Ask for confirmation before
creating consequential actions. 5. Store in the appropriate vault. 6.
Send confirmation.

Direct Essential Space access is a research item until confirmed on the
exact phone/software version.

### Workflow 6 --- Company Status

Trigger: User asks for status or an approved scheduled summary.

Steps: 1. Read permitted Jira items. 2. Retrieve permitted email/project
signals. 3. Query company RAG if technical context is needed. 4.
Summarize progress, blockers, and next actions. 5. Return concise
results to the phone.

### Workflow 7 --- Remote Mac Action

Trigger: Authenticated phone command.

Steps: 1. Validate identity and permission. 2. Check whether Mac agent
is online. 3. Validate requested action against an allowlist. 4. Request
confirmation for sensitive actions. 5. Send command to local Mac agent.
6. Execute through supported macOS automation. 7. Return status and
logs.

------------------------------------------------------------------------

## 10. Development Roadmap

Build the system incrementally. Each phase must deliver something
usable.

### Phase 0 --- Discovery and validation

-   Confirm Mac model, RAM, and macOS version.
-   Confirm Nothing OS and Essential Space version.
-   Verify Essential Space integration options on Phone (3a) Lite.
-   Inspect available Cursor agent integration options.
-   Confirm company policies for Jira, Gmail, RAG, codebase, and meeting
    data.
-   Choose n8n hosting.
-   Define Google OAuth scopes and notification channel.

### Phase 1 --- JARVIS foundation

-   Set up n8n.
-   Create Telegram bot.
-   Create basic database or start with Google Sheets for simple
    records.
-   Add authentication and configuration management.
-   Build a simple command/notification workflow.
-   Add logging and error handling.

### Phase 2 --- Career Manager

-   Gmail job-alert intake.
-   Extraction and deduplication.
-   Deterministic filtering.
-   Shortlist generation.
-   Gemini/search research only if API access and budget permit.
-   Telegram job notifications.
-   Job tracking sheet.

### Phase 3 --- Personal Manager

-   Google Calendar integration.
-   Daily briefing.
-   Tasks and reminders.
-   Learning roadmap and progress.
-   Diet/food logging.
-   Personal memory with edit controls.

### Phase 4 --- Nothing OS integration

-   Validate Essential Space access.
-   Implement supported sharing/export/MCP integration if available.
-   Add quick-capture flow.
-   Add notification and Android shortcuts.
-   Explore Tasker only where native Android features are insufficient.

### Phase 5 --- macOS local agent

-   Build a small authenticated local service.
-   Add allowlisted actions for app launch, volume, Shortcuts, files,
    and browser.
-   Integrate with JARVIS cloud through a secure connection.
-   Add status reporting and approval flows.
-   Test sleep/offline/reconnection behaviour.

### Phase 6 --- Company Manager

-   Integrate approved Jira and company Gmail access.
-   Connect to company RAG through approved interfaces.
-   Connect Cursor through supported agent interfaces.
-   Add remote status checks and task delegation.
-   Add meeting intelligence only after privacy and policy approval.

### Phase 7 --- Advanced agentic capabilities

Introduce LangGraph or another agentic framework for workflows that
need: - Multi-step planning. - Stateful task execution. - Dynamic tool
selection. - Complex research. - Multi-agent coordination. - Human
approvals and recovery.

### Phase 8 --- Dedicated mobile app

-   React Native app.
-   Voice/text commands.
-   Today dashboard.
-   Career and personal dashboards.
-   Push notifications.
-   Remote Mac control.
-   Essential Space handoff where supported.

------------------------------------------------------------------------

## 11. Non-Goals and Things to Avoid

-   Do not build a flashy holographic UI before core workflows work.
-   Do not create a separate autonomous agent for every trivial action.
-   Do not use LangGraph for simple scheduled workflows that n8n handles
    well.
-   Do not assume consumer AI subscriptions include API usage.
-   Do not automate the Gemini or LinkedIn website through fragile
    browser scripts when supported APIs or permitted methods exist.
-   Do not scrape LinkedIn or automate engagement in ways that violate
    its terms.
-   Do not secretly record meetings.
-   Do not mix company confidential data with personal memory.
-   Do not allow unrestricted shell or desktop access from a cloud
    agent.
-   Do not send notifications for every small event.
-   Do not make Essential Space MCP availability a hard dependency until
    verified on the user's exact device.

------------------------------------------------------------------------

## 12. Initial Success Criteria

The first useful release should meet these criteria:

1.  A LinkedIn job-alert email can be parsed and deduplicated
    automatically.
2.  The system can shortlist relevant roles and send a clear Telegram
    digest.
3.  The user receives a useful morning schedule briefing.
4.  The user can add a learning task or reminder through a simple
    message.
5.  The user can record a meal and retrieve a daily estimate.
6.  The user can see whether the Mac agent is online.
7.  The user can trigger at least a few safe, allowlisted Mac actions
    remotely.
8.  Personal, career, and company data remain separated.
9.  Workflow failures are visible and recoverable.
10. The system operates within the agreed low-cost budget.

------------------------------------------------------------------------

## 13. Open Questions for the Implementing Agent

Do not guess these. Ask the user or inspect the relevant environment
before making implementation decisions.

1.  Exact Mac model, chip, RAM, and macOS version.
2.  Exact Nothing OS and Essential Space version on Phone (3a) Lite.
3.  Whether Essential Space supports an official integration/MCP
    connection on this device.
4.  Whether Google Calendar or Apple Calendar is the primary calendar.
5.  Which Google account should be used for personal workflows.
6.  Whether n8n should be self-hosted or hosted in the cloud.
7.  Which Telegram account/chat should receive notifications.
8.  Which job titles, locations, experience levels, and work modes are
    preferred.
9.  Which company integrations are approved for personal automation
    access.
10. Which Cursor cloud/CLI/agent interfaces are available under the
    user's current setup.
11. Whether company-approved AI endpoints are available for internal RAG
    and meeting assistance.
12. Which actions should be automatic and which must require
    confirmation.

------------------------------------------------------------------------

## 14. Guidance to Any AI Agent Continuing This Project

When working on Project JARVIS:

-   Treat this document as the product context and initial
    specification, not proof that every integration is technically
    available.
-   Verify current official documentation, API capabilities, pricing,
    quotas, and device support before implementation.
-   Prefer the simplest working solution.
-   Start with n8n workflows; introduce custom backend code and
    LangGraph only when justified.
-   Keep integrations modular and replaceable.
-   Keep personal, career, and company data isolated.
-   Do not assume access to the user's company systems without explicit
    authorization.
-   Do not assume the user's Gemini or ChatGPT subscription includes API
    credits.
-   Do not claim Essential Space MCP support on Phone (3a) Lite until
    verified.
-   Build and test one end-to-end workflow at a time.
-   Document environment variables, OAuth scopes, deployment, recovery,
    and operating costs.
-   Provide a short explanation of trade-offs before introducing a new
    paid service or major dependency.

**North-star outcome:** The user should be able to manage career
opportunities, personal routines, learning, everyday device actions, and
approved company workflows from one assistant across Nothing OS and
macOS---without needing to manually coordinate many separate
applications.
