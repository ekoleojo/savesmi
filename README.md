# Savesmi (`savesmi.com`) — Autonomous Nigerian Market Intelligence & Comparison Engine

> **Compare. Switch. Save.** — Nigeria's AI-orchestrated product comparison, pricing intelligence, and order concierge platform priced transparently in Nigerian Naira (`₦`).

[![Production](https://img.shields.io/badge/Production-savesmi.com-047857?style=flat-square)](https://savesmi.com)
[![Firebase](https://img.shields.io/badge/Backend-Firebase_%26_Cloud_Run-0F172A?style=flat-square)](https://firebase.google.com)
[![AI Engine](https://img.shields.io/badge/Agents-Gemini_4_Hydrogen_%26_Neon-D97706?style=flat-square)](https://ai.google.dev)

---

## Overview

**Savesmi 2.0** evolves traditional manual price-comparison directories into an **autonomous, multi-agent market intelligence engine** with Human-in-the-Loop (HITL) governance.

Instead of relying on manual catalog entry, a specialized **5-Agent Swarm** continuously crawls Nigerian e-commerce portals, telecom/ISP rate cards, solar distributors, and local market chatter—synthesizing normalized Naira (`₦`) comparisons, evaluating macro/FX viability, and pitching ready-to-publish listings to the Super Admin Approval Inbox.

### Core Capabilities
* **Consumer Comparison Storefront:** Side-by-side comparison tray (up to 3 offers), Nigerian Naira Savings & Total Cost of Ownership (TCO) calculators (e.g., Petrol Generator vs. Lithium Solar payback, Cost-per-GB broadband), live price-drop alerts, and trackable order/quote requests (`#SM-XXXXX`).
* **Autonomous 5-Agent Swarm:** Asynchronous event-driven agents communicating via a Firestore Blackboard architecture (`Scout` → `Product Architect` → `Market Analyst` → `Approval Concierge` → `Growth & Lifecycle`).
* **Savings Room Back Office (`/admin`):** Role-based operations center featuring the **Executive Approval Inbox**, **Agent Fleet Monitor**, **Customer Service Order & Saves Console**, and **Super Admin Governance** (custom RBAC, affiliate campaigns, Paystack/Flutterwave billing).

---

## Multi-Agent Architecture

Agents operate inside a strict sandbox (`approval_queue`) and **never** mutate live consumer collections without explicit Super Admin approval.

```text
[ Nigerian Web Sources: Jumia, Konga, Jiji, Starlink NG, MTN/Airtel, Solar Vendors, Nairaland ]
                                           │
                                           ▼
  ┌─────────────────────────────────────────────────────────────────────────────────────┐
  │                       SAVESMI AGENT ORCHESTRATION BUS (FIRESTORE)                   │
  │                                                                                     │
  │  1. Scout Agent (Gemini 4 Hydrogen + Search Grounding)                              │
  │     └─► Crawls Nigerian web & emits TREND_DETECTED / PRICE_SHIFT_DETECTED           │
  │                                           │                                         │
  │  2. Product Architect Agent (Gemini 4 Hydrogen)                                     │
  │     └─► Normalizes Naira specs, deduplicates catalog, drafts DRAFT_PRODUCT          │
  │                                           │                                         │
  │  3. Market Analyst Agent (Gemini 4 Neon)                                            │
  │     └─► Scores viability (1–100), FX sensitivity, competitor density & margin       │
  │                                           │                                         │
  │  4. Approval Concierge Agent (Gemini 4 Neon + agent_memory)                         │
  │     └─► Synthesizes executive decision card & learns from past admin edits          │
  │                                           │                                         │
  │                                           ▼                                         │
  │           [ HUMAN-IN-THE-LOOP GATE: Super Admin Approval Inbox ]                    │
  │            (Approve & Publish  |  Request Revision  |  Reject)                      │
  │                                           │                                         │
  │                     ┌─────────────────────┴─────────────────────┐                   │
  │                     ▼                                           ▼                   │
  │  5a. Marketing & Push Agent                      5b. Catalog Lifecycle Agent        │
  │      Generates WhatsApp/X copy & SEO                 Monitors daily Naira price drift │
  └─────────────────────────────────────────────────────────────────────────────────────┘
