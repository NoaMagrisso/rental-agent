# Architecture

Four diagrams of the apartment-search agent, as of 2026-12-12: two overviews first, then two detailed diagrams.

- **The two overviews** are written by hand, to be read in ten seconds. Unit tests check that they name every node of the real graph, which steps are the model and which are code, and the caps of the agent. No test checks how they are drawn.
- **Diagram 1, the agent flow,** is drawn from the real LangGraph graph of `agent.py` by `architecture_diagram.py`. A unit test fails when it no longer matches the graph.
- **Diagram 2, data, tools and guardrails,** is written by hand. No test checks it.

What is built today is stage e2 (the fixed pipeline of e1 inside a small bounded loop, with a question to the renter and a relaxation step) and one action: a visit to a listing as a local calendar file, written by a tool of our own MCP server and only after the renter approved it. The action and the server were tested with unit tests only (fake models; one test starts the real server as a subprocess): no conversation with a real model has used them. Everything marked **planned** is not in the code.

The two overviews, the block of diagram 1 and diagram 2 were changed on 2026-12-12 and were not looked at as drawn diagrams since: only their text was checked, by the unit tests (diagram 2 by no test).

## Overview 1. The agent flow

One turn, from the renter's message to the cards, to a question, or to a visit file. Details below: [1. The agent flow](#1-the-agent-flow).

```mermaid
flowchart TD
	message(["Renter message"]):::io
	understand("understand<br/>1 model request"):::model
	check_criteria("check_criteria<br/>validates, no repair"):::code
	stop("stop with message<br/>place not in data"):::code
	search("search<br/>filters, rules, embeddings"):::code
	route("route<br/>go on, ask, or nothing found / too many"):::code
	ask_user("ask_user<br/>interrupt, the question is built in code"):::code
	relax_or_narrow("relax_or_narrow<br/>model: relax one feature, or ask"):::model
	explain("explain<br/>code reasons + one model sentence"):::model
	results_only("results only<br/>number check failed"):::code
	cards(["Cards to renter"]):::io
	question(["Question to renter"]):::io
	propose_action("propose_action<br/>visit command read in code, preview tool"):::code
	approve_action("approve_action<br/>interrupt, shows what will be written"):::code
	write_action("write_action<br/>write tool, once, after approval"):::code
	approval_question(["Approval question to renter"]):::io
	visit_file(["Visit file (.ics) in visits/"]):::io

	message --> understand --> check_criteria --> search --> route --> explain --> cards
	message -->|"a visit command"| propose_action --> approve_action --> approval_question
	approval_question -->|"the reply is a new turn"| approve_action
	approve_action -->|"approved"| write_action --> visit_file
	approve_action -->|"any other reply"| understand
	check_criteria --> stop
	route --> ask_user
	route --> relax_or_narrow
	relax_or_narrow --> search
	relax_or_narrow --> ask_user
	relax_or_narrow --> explain
	ask_user --> question
	question -->|"the answer is a new turn"| understand
	explain --> results_only

	subgraph legend["Legend"]
		legend_model("Model request"):::model
		legend_code("Code step"):::code
	end
	cards ~~~ legend_model
	cards ~~~ legend_code

	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef io fill:#f5f5f5,stroke:#9e9e9e,color:#1a1a1a
```

The overview shows steps, not graph nodes: in the code `check_criteria` runs inside the node `understand`. There is one `route`, after `search`, and it is plain code. `relax_or_narrow` sends a model request only when nothing was found and a feature can be relaxed; when too many listings were found, code adds a narrowing question to the cards. A message whose first word is the visit command goes to `propose_action` and is never sent to the model: the three action steps are code, and code calls the two tools of the MCP server. Only the approving word approves; the declining word ends the turn, and any other reply cancels the visit and is read as a message (a new visit command goes back to `propose_action`, not drawn).

## Overview 2. Data, tools and guardrails

What the agent reads and writes, the tools it calls, and the four guardrails. Details below: [2. Data, tools and guardrails](#2-data-tools-and-guardrails).

```mermaid
---
config:
  flowchart:
    rankSpacing: 25
    nodeSpacing: 25
---
flowchart TB
	subgraph system[" "]
		direction LR
		subgraph local_data["Local data"]
			direction TB
			listings["listings.json<br/>merged corpus"]:::io
			index["index (.npy)<br/>sentence vectors"]:::io
			runs["runs/ log<br/>JSONL + manifest"]:::io
			visits["visits/<br/>.ics files, by the server"]:::io
			listings ~~~ index ~~~ runs ~~~ visits
		end
		agent("LangGraph agent<br/>e1, e2 and one action built<br/>typed state, checkpointer"):::io
		subgraph mcp_server["Own MCP server, a subprocess"]
			direction TB
			preview_visit_event("preview_visit_event<br/>the file text, writes nothing"):::code
			create_visit_event("create_visit_event<br/>.ics file, after approval"):::code
			search_listings("search_listings<br/>planned as a tool"):::planned
			total_monthly_cost("total_monthly_cost<br/>planned as a tool"):::planned
			draft_inquiry("draft_inquiry<br/>draft only, approval"):::planned
			preview_visit_event ~~~ create_visit_event ~~~ search_listings ~~~ total_monthly_cost ~~~ draft_inquiry
		end
		local_data <--> agent
		agent -->|"MCP over stdio"| mcp_server
	end

	subgraph guardrails["Guardrails"]
		direction LR
		number_check["Number check<br/>digits vs fields"]:::code
		caps["Caps<br/>4 requests, 8 steps per turn<br/>4 tool calls per turn"]:::code
		no_profiling["No profiling<br/>guardrail 5, prompt rule"]:::model
		approval["Approval<br/>the renter approves before<br/>any write tool"]:::code
		number_check ~~~ caps ~~~ no_profiling ~~~ approval
	end
	system ~~~ guardrails

	%% Empty space under the guardrails: GitHub puts its zoom buttons in the bottom-right corner.
	zoom_margin["&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;"]
	guardrails ~~~ zoom_margin


	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
	classDef io fill:#f5f5f5,stroke:#9e9e9e,color:#1a1a1a
	style system fill:none,stroke:none
	style zoom_margin fill:none,stroke:none
```

The styles of overview 1, and a dashed one for what is planned. The MCP server is built with two tools, both about a visit: one answers the text of the calendar file and writes nothing, the other writes the file into `visits/`, and the agent calls it only after the renter approved that text. The search and the cost calculation are not tools of the server: the agent calls `search.py` and `costs.py` directly, as before. Blue is code that exists, dashed is planned.

## Legend

The styles of the two detailed diagrams below.

```mermaid
flowchart LR
	model_step("model step:<br/>sends a request to the language model"):::model
	code_step("code step:<br/>plain code, with unit tests"):::code
	planned_step("planned:<br/>not in the code yet"):::planned
	turn_outcome(["a way a turn ends"]):::outcome
	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
	classDef outcome fill:#eeeeee,stroke:#616161,color:#1a1a1a
```

## 1. The agent flow

One turn of a conversation: the renter writes a message, and the agent answers with up to three listings, or with a question.

<!-- agent-flow: written by architecture_diagram.py from the graph of agent.py. Do not edit by hand. -->
```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	understand(understand)
	search(search)
	route(route)
	ask_user(ask_user)
	relax_or_narrow(relax_or_narrow)
	explain(explain)
	propose_action(propose_action)
	approve_action(approve_action)
	write_action(write_action)
	__end__([<p>__end__</p>]):::last
	__start__ -. &nbsp;command&nbsp; .-> propose_action;
	__start__ -. &nbsp;message&nbsp; .-> understand;
	approve_action -. &nbsp;continue&nbsp; .-> __end__;
	approve_action -. &nbsp;command&nbsp; .-> propose_action;
	approve_action -. &nbsp;message&nbsp; .-> understand;
	approve_action -. &nbsp;write&nbsp; .-> write_action;
	ask_user -. &nbsp;command&nbsp; .-> propose_action;
	ask_user -. &nbsp;message&nbsp; .-> understand;
	propose_action -. &nbsp;continue&nbsp; .-> __end__;
	propose_action -. &nbsp;approve&nbsp; .-> approve_action;
	relax_or_narrow -. &nbsp;ask&nbsp; .-> ask_user;
	relax_or_narrow -. &nbsp;continue&nbsp; .-> explain;
	relax_or_narrow -. &nbsp;relax&nbsp; .-> search;
	route -. &nbsp;ask&nbsp; .-> ask_user;
	route -. &nbsp;continue&nbsp; .-> explain;
	route -.-> relax_or_narrow;
	search --> route;
	understand --> search;
	explain --> __end__;
	write_action --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
	%% Overlay, written by hand in architecture_diagram.py. Everything above is drawn by LangGraph.
	%% The label of every node: is the step the model or code.
	understand("understand [model]<br/>then check_criteria [code]")
	search("search [code]<br/>hard requirements, rules score, similarity")
	route("route [code]<br/>go on, ask the renter,<br/>or nothing found / too many")
	ask_user("ask_user [code, an interrupt]<br/>a question built in code;<br/>the renter's answer is a new turn")
	relax_or_narrow("relax_or_narrow [model + code]<br/>nothing found: the model relaxes one feature<br/>of a closed list, or asks<br/>too many: code asks to narrow")
	explain("explain [model + code]<br/>the model adds one sentence per listing<br/>code checks every number in it")
	propose_action("propose_action [code, calls an MCP tool]<br/>reads the visit command, gets the preview of the file<br/>and checks it; nothing is written")
	approve_action("approve_action [code, an interrupt]<br/>shows what will be written;<br/>only the approving word approves")
	write_action("write_action [code, calls an MCP tool]<br/>the write tool, once,<br/>with the approval of what was shown")
	%% Ways a turn ends. They are in the code, and are not edges of the graph.
	place_not_in_data(["place_not_in_data<br/>no search, the place is named to the renter"])
	asked(["asked<br/>the turn ends with the question,<br/>and the graph waits at ask_user"])
	without_sentence(["answered, without the sentence of the model<br/>the cards and the reasons built in code are shown"])
	approval_asked(["approval_asked<br/>the turn ends with the approval question,<br/>and the graph waits at approve_action"])
	understand -.->|"a place that is not in the data"| place_not_in_data;
	ask_user -.->|"the interrupt"| asked;
	explain -.->|"the number check fails, the model fails,<br/>or a cap is reached"| without_sentence;
	approve_action -.->|"the interrupt"| approval_asked;
	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef outcome fill:#eeeeee,stroke:#616161,color:#1a1a1a
	class understand,relax_or_narrow,explain model
	class search,route,ask_user,propose_action,approve_action,write_action code
	class place_not_in_data,asked,without_sentence,approval_asked outcome
```
<!-- agent-flow: end -->

How to read it:

- **The first part of the diagram is what LangGraph draws** for the compiled graph (`get_graph().draw_mermaid()`), not edited: the nine nodes and their edges. A solid arrow is a fixed edge. A dotted arrow is a conditional edge, and its label is the decision: from `route` and from `relax_or_narrow`, the two decision points of the search; from the start and from `ask_user`, where code reads whether the message is a visit command (`command`) or anything else (`message`); and from `propose_action` and `approve_action`.
- **The rest is an overlay written by hand** in `architecture_diagram.py`: the labels, and four ways a turn ends that are not edges of the graph. All its arrows are dotted and labelled.
- **Model or code.** `understand`, `relax_or_narrow` and `explain` send a request to the language model: one each. `search`, `route` and `ask_user` are code, and so are the three action nodes. The model never filters and never ranks, it never words a question to the renter, and it is never given the list of tools: code calls them.
- **`check_criteria` is not a node.** It is a step inside the node `understand`, logged on its own: code checks the model's answer (a place that is not in the data, a date that does not exist, a range upside down) before anything is searched. In the same way `check_explanation`, the number check, is a step inside `explain`, and `check_decision` is a step inside `relax_or_narrow`.
- **`route` is plain code.** It reads what the model reported in `understand` and what the search counted, and decides: `continue` to the explanation; `ask`, when the renter gave a budget without saying what it covers and the answer can add a listing (the only question that may come before the first cards); or `relax_or_narrow`, when nothing was found or more than 10 listings meet every requirement.
- **`ask_user` is a LangGraph interrupt.** The graph stops there and the turn ends with the question, which is built in code (`questions.py`). The renter's next message resumes the graph from `ask_user` and goes to `understand`, with the question next to it. That message is a new turn, with caps of its own. A visit command as that message goes to `propose_action` instead; the question was shown, so it is not asked again, and the next message is still read next to it.
- **`relax_or_narrow` has two cases.** Nothing found: code first asks "required or preferred?" about a feature the renter named with no word that makes it required, when that feature alone rules out a listing (no model request). Otherwise code offers the model the required features of a closed list (parking, balcony, elevator, storage, air conditioning), and the model relaxes one of them for this answer only (`relax`, back to `search`) or chooses to ask (`ask`). With nothing to offer, or when relaxing everything would still find nothing, code asks without a model request. Too many: code adds a narrowing question to the first three listings (`continue`), with no model request. Every question holds a count of the funnel. A budget, a place, a number of rooms, a date or a term of the rental is never relaxed by the agent.
- **The loop is bounded by the caps only:** 8 steps and 4 model requests per turn. One relaxation fits; after a second one the listings are shown without the model's sentence.
- **An action is three nodes, and no model request.** A message whose first word is the visit command ("ביקור", then the number of a card of the last answer that showed cards, a date, a start, and optionally a length) is read in code (`actions.py`). `propose_action` calls the tool `preview_visit_event` of the MCP server through `tool_client.py`, and checks that the text it answered is, to the letter, the text the agent builds from the listing it showed. A command that cannot be read, a refusal of the tool (a date in the past, a file that exists) or a tool that fails ends the turn there, with the reason in words.
- **`approve_action` is a LangGraph interrupt, and guardrail 3.** The turn ends with the approval question: the file, the listing, the day and the hours, and the text of the file as it will be written. The reply is a new turn. Only the word "כן" approves, and the approval is of exactly the arguments that were shown, for one call. "לא" ends the turn. Any other reply cancels the visit and is then read as a message like any other.
- **`write_action` calls `create_visit_event` once.** The server writes only when the hash it is given is the hash of the text it would write now, and never over a file that exists. Nothing is retried: after a write that did not answer, the renter is told that it is not known whether the file was written, and where to look.
- **A cap on tool calls:** 4 per turn. A turn calls a tool once today, so this cap is a backstop. One call has 10 seconds, the start of the server included, and an answer larger than 64 KB is refused.
- **At most two questions in a row.** After two turns in a row that ended with a question and no result, `route` and `relax_or_narrow` ask no third one: the turn shows what the search found, and when that is nothing it says so with the numbers of the funnel. A relaxation is not a question and is not held back. The run log holds a `question_cap` step.
- **Before the graph: the length of the message.** A message longer than 1,000 characters is not read. No node runs, the renter is asked to shorten it, and a question that waits at `ask_user`, or an action that waits at `approve_action`, keeps waiting. This check is in `Agent.turn`, not a node, so it is not drawn in either diagram.
- **Ways a turn ends that are in the code, not in the graph.** When a turn is stopped, the remaining nodes still run and do nothing, so LangGraph draws no edge for it.
  - `place_not_in_data`: the renter named a place the data does not have. Nothing is searched, and the renter is told which place.
  - `asked`: the interrupt of `ask_user`. The answer is the question alone.
  - `approval_asked`: the interrupt of `approve_action`. The answer is the approval question alone.
  - Results without the model's sentence: when the number check rejects the model's answer, the model request fails, or a cap is reached before the explanation. The listings are still shown, with the card and the reasons that code builds.
- **Not drawn:** three more ways a turn ends: `not_understood` (the model's answer could not be used; the message is kept and read with the next one, step 3.12), `no_results` (nothing was found and a cap stopped the turn before a question, or the renter gave no requirement at all), and `limit_reached` (a cap stopped the turn before the search, or before an action step). The four ends of an action after the question are edges of the graph, to its end, and have no box of their own: `action_done`, `action_cancelled`, `action_refused` and `tool_failed`.
- **After the graph ends,** code builds the answer: the card of each listing, why it is in the list, what it leaves open, and which requirement was relaxed (`agent.build_answer`, `explain.cards`).

To write the diagram again after the graph changes (no model, no network):

```
python architecture_diagram.py            writes the diagram between the two markers above
python architecture_diagram.py --check    changes nothing; exits with 1 when this file is out of date
python -m pytest tests/test_architecture_diagram.py
```

## 2. Data, tools and guardrails

Left to right: the local files the agent reads, the four steps of the pipeline, and what a turn reaches. Each guardrail is a hexagon, next to what it guards. The two steps of the loop of stage e2 (`ask_user`, `relax_or_narrow`) are in diagram 1 and are not drawn here, and the three nodes of an action are drawn here as one box.

```mermaid
---
config:
  flowchart:
    rankSpacing: 35
    nodeSpacing: 30
---
flowchart LR
	%% The order of the boxes and of the arrows sets the layout. Look at the drawn diagram after any change here.
	%% Empty space in the bottom-right corner, where GitHub puts its zoom buttons. It holds nothing.
	zoom_margin["&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;"]
	style zoom_margin fill:none,stroke:none

	subgraph model_calls["Model calls"]
		request_caps{{"request caps [code]<br/>4 per turn, 100 per day"}}:::code
		fairness{{"no filtering or ranking<br/>by personal<br/>characteristics<br/>[rule in both prompts]"}}:::model
		llm("language model<br/>gemini-3.5-flash-lite"):::model
	end

	subgraph data_read["Local data, read"]
		listings[("listings.json<br/>200 synthetic listings")]
		index[("index/*.npy<br/>sentence embeddings")]
	end

	subgraph agent["LangGraph agent, the pipeline"]
		understand("understand<br/>[model]"):::model
		search("search<br/>[code]"):::code
		route("route<br/>[code]"):::code
		explain("explain<br/>[model + code]"):::model
		number_check{{"number check [code]<br/>on the model's sentence"}}:::code
		actions("propose, approve, write<br/>[code], a visit command"):::code
	end

	subgraph data_written["Local data, written"]
		runs[("runs/agent-runs.jsonl<br/>the run log")]
		visits[("visits/*.ics<br/>visit files")]
	end

	subgraph tool_calls["Tool calls, in the agent"]
		tool_rules{{"tool rules [code]<br/>closed list, 4 calls per turn,<br/>10 s, 64 KB, answer checked"}}:::code
		approval{{"the renter's approval [code]<br/>an interrupt, of exactly<br/>what was shown, used once"}}:::code
	end

	subgraph mcp_server["MCP server, a subprocess over stdio"]
		preview_visit_event("preview_visit_event<br/>[code, writes nothing]"):::code
		create_visit_event("create_visit_event<br/>[code, writes one file]"):::code
		search_listings("search_listings<br/>[planned as a tool]"):::planned
		total_monthly_cost("total_monthly_cost<br/>[planned as a tool]"):::planned
		draft_inquiry("draft_inquiry<br/>[planned, write-like]"):::planned
	end

	fairness ~~~ zoom_margin
	understand -->|"request"| request_caps
	explain -->|"request"| request_caps
	request_caps --> llm
	fairness --- llm
	listings -->|"read"| search
	index -->|"read"| search
	understand --> search --> route --> explain
	explain --- number_check
	explain -->|"logs"| runs
	actions -->|"tool call"| tool_rules
	tool_rules --> preview_visit_event
	tool_rules --> approval
	approval -->|"approved"| create_visit_event
	create_visit_event -->|"writes"| visits
	search -.-> search_listings
	search -.-> total_monthly_cost
	approval -.-> draft_inquiry

	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
```

How to read it:

- **The lines.** A solid arrow is something the code does today. A dotted arrow is planned. A plain line, with no arrowhead, ties a guardrail to what it guards. A tool call passes through its two guardrails on the way, as a model request passes through the request caps.
- **Everything is local except the language model.** The agent reads `ingested/seed-2126-text-v1/listings.json` (200 synthetic listings, their costs merged at ingest) and `index/seed-2126-text-v1/*.npy` (sentence embeddings of multilingual-e5-base, which runs on the CPU from a local copy). The only thing that leaves the machine is a request to the language model (gemini-3.5-flash-lite, free tier, through `llm_client.py`): two in an ordinary turn, one from `understand` and one from `explain`. A turn that relaxes a feature sends a third, from `relax_or_narrow` (not drawn), through the same caps; a turn that ends in a question sends one. A turn of an action sends none: the command is read in code, and the MCP server is a local process.
- **The run log** is `runs/agent-runs.jsonl`: one JSON line per turn, with every step of the turn. The arrow leaves `explain`, the last step, because the line is written when the turn ends.
- **The request caps** (guardrail 4 of design 9.3) are code, and every request passes them: a model step starts only if all its attempts fit under the cap of the turn (4 requests, 8 steps) and the cap of the day (100 requests). A turn that reaches a cap stops and says so.
- **The number check** (guardrail 2) is code, inside the step `explain`: every number in the model's sentence must match a field of the same listing, a value the cost code computed, a cost the extractor read from the listing's text, or a number the renter wrote. If one number has no source, no sentence of the model is shown for any listing. It checks numbers, not claims made in words.
- **Fairness** (guardrail 5) is a rule in the two prompts: people are never something to search or rank by. No code checks it. The search is not given the renter's profile.
- **The MCP server** (`mcp_server.py`) is our own small server. The agent starts it as a subprocess at the first visit command and talks MCP with it over stdio: no port, no network. It has two tools, both about a visit (`visit_event.py`): `preview_visit_event` answers the exact text of the calendar file and writes nothing; `create_visit_event` writes that file into `visits/`, only when it is given the hash of the text it would write now, and never over a file that exists. The process is given no API key and loads no model client.
- **The search is not a tool of the server.** The step `search` calls `search.py`, which calls `costs.py`, as Python functions. The two dotted arrows from `search` are those same calls, to MCP tools that are planned over that code. `draft_inquiry` does not exist; it is the first to be cut if time is short.
- **The tool rules** (`tool_client.py`) are code in the agent, and every tool call passes them: a closed list of two tools, typed arguments, at most 4 calls per turn, one timeout of 10 seconds for a call, an answer of at most 64 KB, and an answer that is checked against a closed schema and against the request before anyone sees it. What a tool answered is data, never instructions (guardrail 1, extended to tool results). No model chooses a tool: code calls them.
- **The renter's approval** (guardrail 3) is a LangGraph interrupt in the agent, before the one tool that writes. The question shows the text of the file. Only the approving word approves, and the approval covers exactly the arguments that were shown, for one call. The server cannot know that a person approved; what it enforces is that nothing is written that was not previewed first.
- **The visit files** are `visits/*.ics`, outside git: local time with no time zone, no guest and no organizer, and nothing is sent anywhere.
- **Not drawn:** guardrail 1 for listing texts (the text of a listing is data, never instructions), and the ingest that builds `listings.json` once, offline (`ingest.py`).
- **The empty space under "Model calls" is deliberate.** GitHub puts its zoom buttons in the bottom-right corner of a diagram, and they covered that box. An invisible node (`zoom_margin`) keeps the corner empty.
