# Story & Scene Generation Pipeline — Flow and Sequence Diagrams

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Story & Scene Generation Pipeline — Diagrams

Diagrams for the **story → shot planning** stages — with every LLM call marked. Image, video and narration generation and the Agent Assistant are out of scope.

The diagrams are Mermaid: GitHub and VS Code's Mermaid preview render them. Line numbers refer to the working tree at the time of writing and drift as the code changes.

**How to read them.** Diagram 3 is the one-page overview. Diagrams 4–7 zoom into one stage each as flow diagrams; diagrams 8 and 9 show the same stages as sequence diagrams. The LLM call IDs (S1–S7, P1–P4) are the same everywhere and are defined in section 1. In the flow diagrams yellow nodes talk to the LLM. In the sequence diagrams a yellow band is an LLM call, and a pink background means the call only happens when the check before it fails.

## 1. Every LLM call in this part of the pipeline

There are 11 call sites — 7 in the story engine, 4 in the shot planner.

| ID | Call site | Runs when | Thinking |
|----|-----------|-----------|----------|
| S1 | `build_story` — `core/story_engine.py:725` | Always, standard path — Pass 1, the master script | off |
| S2 | `build_story` — `core/story_engine.py:778` | Always, standard path — Pass 2, break the script into scenes | off |
| S3 | `parse_story_json_with_retry` — `core/story_engine.py:94` | S2's output is not parseable JSON (one attempt) | off |
| S4 | `ensure_dialogue_language` — `core/story_engine.py:618` | `movie/*` director, the idea names a non-transliterated dialogue language written in a non-Latin script, and not one line came back in that script (one attempt) | off |
| S5 | `fit_story_dialogue` — `core/story_engine.py:549` | `movie/*` director with a target length, and the dialogue is too sparse or a scene is over-full (one attempt) | off |
| S6 | `build_story_then_vs_now` — `core/story_engine.py:861` | Always on the ThenVsNow path — replaces S1–S5 | off |
| S7 | `build_story_asmr_glass_cutting` — `core/story_engine.py:946` | Always on the ASMR path — replaces S1–S5 | off |
| P1 | `plan_shots` — `core/shot_planner.py:1614` | Scene count ≤ batch size — the whole plan in one call | configured level |
| P2 | `plan_shots_batch` — `core/shot_planner.py:644` | Once per batch when the scene count exceeds the batch size | configured level |
| P3 | `validate_and_repair_shots` — `core/shot_planner.py:906` | A planned `video_prompt` fails structural validation — one call per plan or batch, plus one per dialogue rewrite | configured level |
| P4 | `_rewrite_scene_dialogue` — `core/shot_planner.py:376` | A scene's scripted lines are not all spoken by its shots — one call per such scene | configured level |

**Thinking.** `build_story*` calls `provider.disable_thinking()` on its provider instance and passes that same instance to S3–S5. The shot planner calls `get_provider()` for each call — a fresh instance, at the level configured in Settings.

**How many calls a run makes**

- Documentary with N scenes, default batch size of 1: **2 + N** calls — S1, S2 and one of P1 / P2 per scene — when nothing needs repairing.
- Movie: up to 3 more on the story side (S3, S4, S5). Each batch can add P3 and, per scene with unspoken lines, P4 plus at most one more P3. Every unparseable answer repeats P1 / P2 once.
- ThenVsNow / ASMR: **1** call.

## 2. What every call has in common

- One call is `provider.ask(prompt, response_format="application/json")`: a single prompt with no conversation history, sent as one user message.
- JSON is demanded by the prompt. Only the Gemini provider turns the hint into a JSON response mode (`response_mime_type`); the other providers just log the hint.
- No retry inside `ask()`. An error is raised to the caller — the only retries are the ones drawn below (S3, and the shot planner's second attempt).
- With `LLM_STREAM_TO_CONSOLE` on (default) the answer streams to the console token by token; the assembled text is what the pipeline parses.
- Every call is logged to `output/logs/`: `llm_calls.jsonl` (one line per call — provider, model, prompt, output, elapsed) and `llm_io.log` (prompt, response, and the raw wire request and response with auth headers redacted). Both feed the Logs page.

## 3. Flow diagram — end to end

```mermaid
flowchart TD
    IDEA(["Idea · story director · target length (optional)"])

    subgraph ENTRY["Entry points"]
        direction LR
        WEB1["Web UI<br/>POST …/story/generate<br/>new project · regenerate story"]
        WEB2["Web UI<br/>POST …/shots/replan<br/>whole story · one scene"]
    end

    IDEA --> ROUTE
    WEB1 --> ROUTE

    ROUTE{"Which story builder?"}
    ROUTE -->|"director under asmr/"| S7
    ROUTE -->|"director under then_vs_now/"| S6
    ROUTE -->|"any other director<br/>documentary · movie · …"| B

    S7["LLM call S7<br/>build_story_asmr_glass_cutting<br/>ONE call returns story and shots"]
    S6["LLM call S6<br/>build_story_then_vs_now<br/>ONE call returns story and characters"]
    B["build_story<br/>2 passes — S1, S2<br/>up to 3 conditional repairs — S3, S4, S5<br/>detail in diagrams 4 and 5"]

    S6 --> TVN["generate_shots_from_then_vs_now_story()<br/>one FLFI2V shot per character · no LLM"]
    S7 --> READY
    TVN --> READY["Shots are already planned<br/>scene graph and shot planner are skipped"]

    B --> STORY[["story.json"]]
    STORY -->|"Web · /shots/replan<br/>hands story.json to the planner as is"| PLAN
    WEB2 --> PLAN

    PLAN["plan_shots()<br/>one call per batch — P1 or P2<br/>conditional repairs — P3, P4<br/>detail in diagrams 6 and 7"]

    READY --> SHOTS[["shots.json"]]
    PLAN --> SHOTS
    SHOTS --> NEXT(["Next stages — not covered here<br/>images · reference sheets · videos · narration"])

    classDef llm fill:#fde68a,stroke:#b45309,stroke-width:2px,color:#1c1917
    classDef io fill:#ecfccb,stroke:#4d7c0f,color:#1a2e05
    classDef pure fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class S6,S7,B,PLAN llm
    class IDEA,STORY,SHOTS io
    class TVN,READY pure
```

Yellow nodes talk to the LLM, grey nodes are pure Python, green nodes are inputs and files.

## 4. Flow diagram — story: the two passes

`build_story` first asks for a master script, then asks a second time to break that script into scenes.

```mermaid
flowchart TD
    START(["build_story(idea, director,<br/>target_length, aspect_ratio)"]) --> PROV["get_provider()<br/>provider.disable_thinking()"]
    PROV --> MDIR["resolve_master_script_director()<br/>FAMILY/_base/master_script.md when the family ships one<br/>otherwise documentary/_base/master_script"]
    PROV --> LANG["detect_dialogue_language(idea)<br/>regex over the idea text · no LLM"]

    MDIR --> MFOUND{"master script<br/>director found?"}
    MFOUND -->|yes| MFILL["load_director_prompt('story', idea, …)<br/>fill_story_placeholders()<br/>VIDEO_LENGTH · MASTER_WORD_COUNT<br/>word budgets · DIALOGUE_LANGUAGE"]
    MFOUND -->|"no — file missing"| MFALL["inline fallback prompt<br/>'write a full voice-over script'"]
    LANG --> S1
    MFILL --> S1
    MFALL --> S1

    S1["LLM call S1 · always<br/>Pass 1 — the master script"]
    S1 --> MPARSE{"parse_llm_json()<br/>valid?"}
    MPARSE -->|yes| MOK["master_script = the master_script field<br/>title and style kept as fallbacks"]
    MPARSE -->|"no — no repair for Pass 1"| MFAIL["master_script = the idea<br/>no fallback title or style"]

    MOK --> P2IN
    MFAIL --> P2IN
    P2IN["scene_idea = the idea +<br/>'MASTER SCRIPT TO BREAK DOWN INTO SCENES'"]
    P2IN --> DFOUND{"story director<br/>found?"}
    DFOUND -->|yes| DFILL["load_director_prompt('story', scene_idea, …)<br/>includes expanded · fill_story_placeholders()"]
    DFOUND -->|"no — file missing"| DFALL["inline legacy prompt<br/>narrated scene schema"]

    DFILL --> S2
    DFALL --> S2
    S2["LLM call S2 · always<br/>Pass 2 — scenes from the master script"]
    S2 --> SPARSE{"story JSON<br/>parses?"}
    SPARSE -->|yes| MERGE
    SPARSE -->|no| S3["LLM call S3 · conditional<br/>JSON repair — the raw text is sent back"]
    S3 --> S3OK{"parses now?"}
    S3OK -->|no| FAIL(["raise ValueError<br/>nothing is saved"])
    S3OK -->|yes| MERGE["title and style — Pass 2 wins,<br/>Pass 1 fills the gaps<br/>story.master_script = master_script<br/>→ continue in diagram 5"]

    classDef llm fill:#fde68a,stroke:#b45309,stroke-width:2px,color:#1c1917
    classDef io fill:#ecfccb,stroke:#4d7c0f,color:#1a2e05
    classDef pure fill:#f1f5f9,stroke:#64748b,color:#0f172a
    classDef fail fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    class S1,S2,S3 llm
    class START,MERGE io
    class FAIL fail
    class PROV,MDIR,LANG,MFILL,MFALL,MOK,MFAIL,P2IN,DFILL,DFALL pure
```

## 5. Flow diagram — story: validation and dialogue fix-ups

After the two passes the pipeline checks its own result with plain Python; each failed check can switch on one more LLM call.

```mermaid
flowchart TD
    START(["story dict after Pass 2<br/>title · style · master_script merged"]) --> TL{"target_length given?"}
    TL -->|yes| DUR["total_duration = target<br/>validate_and_adjust_scene_durations()<br/>within 15% of target → kept<br/>otherwise every scene is rescaled proportionally<br/>assign_scene_ids() — fresh stories get stable text labels '1', '2', …"]
    TL -->|"no — scene ids are normalised<br/>after the dialogue step"| FIN
    DUR --> FIN["finalize_story_dialogue()"]
    FIN --> MOVIE{"director family<br/>is movie?"}
    MOVIE -->|"no — narrated story"| OUT
    MOVIE -->|yes| NORM["normalize_scene_dialogue()<br/>no LLM"]
    NORM --> LANGCHK{"the idea names a dialogue language,<br/>not as transliteration?"}
    LANGCHK -->|no| FIT
    LANGCHK -->|yes| WRONG{"dialogue_in_wrong_script()<br/>a non-Latin-script language, and<br/>not one line written in it?"}
    WRONG -->|no| FIT
    WRONG -->|yes| S4["LLM call S4 · conditional<br/>dialogue translation"]
    S4 --> S4M["a scene takes the translated lines only when<br/>line count and speakers match one to one<br/>and the lines are now in that script"]
    S4M --> FIT{"target_length given?"}
    FIT -->|no| OUT
    FIT -->|yes| GAPS{"dialogue too sparse — dialogue_gaps()<br/>or a scene over-full — overfull_scenes()?"}
    GAPS -->|no| OUT
    GAPS -->|yes| S5["LLM call S5 · conditional<br/>dialogue fit repair"]
    S5 --> S5M["_merge_repaired_scenes()<br/>each scene keeps the repaired version<br/>only where it fits better · scene durations stay"]
    S5M --> S5V{"improved and<br/>not regressed?"}
    S5V -->|yes| MERGED["use the merged scenes"]
    S5V -->|"no — keep the original scenes"| OUT
    MERGED --> OUT(["story JSON string<br/>saved as story.json"])

    classDef llm fill:#fde68a,stroke:#b45309,stroke-width:2px,color:#1c1917
    classDef io fill:#ecfccb,stroke:#4d7c0f,color:#1a2e05
    classDef pure fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class S4,S5 llm
    class START,OUT io
    class DUR,FIN,NORM,S4M,S5M,MERGED pure
```

## 6. Flow diagram — shot planning: scheduling the batches

`plan_shots(scene_graph, max_shots, shots_director, shots_per_scene, max_shot_duration, video_generation_type, r2v_mode)` prepares one planning instruction, then plans the scenes one batch at a time.

```mermaid
flowchart TD
    IN(["plan_shots(scene graph + characters,<br/>or the full story JSON)"]) --> PREP["missing scene_ids are filled (stored labels kept)<br/>characters_block = build_characters_block()"<br/>canonicalize_scene_cast() — scene names matched<br/>to the story cast and props<br/>base_override — r2v · r2v_singularity · t2v base (none for i2v)"]
    PREP --> HASDUR{"scenes carry<br/>scene_duration / scene_length?"}
    HASDUR -->|yes| DUR["duration-driven<br/>the LLM chooses the shot count<br/>and clip lengths per scene"]
    HASDUR -->|no| HASMAX{"max_shots given?"}
    HASMAX -->|yes| EVEN["even split of max_shots<br/>across the scenes"]
    HASMAX -->|no| SPC{"shots_per_scene > 0?"}
    SPC -->|yes| NPER["N to N+2 shots per scene"]
    SPC -->|no| FREE["free — as many shots<br/>as the story needs"]

    DUR --> TUNE
    EVEN --> TUNE
    NPER --> TUNE
    FREE --> TUNE
    TUNE["get_llm_tuning(provider)<br/>batch_size = SHOT_GENERATION_BATCH_SIZE (default 1)<br/>threads = MAX_PARALLEL_BATCH_THREADS (default 5)"]
    TUNE --> BATCHED{"scene_count > batch_size?"}
    BATCHED -->|"no — one batch"| SINGLE["planned inline by plan_shots()<br/>LLM call P1"]
    BATCHED -->|"yes — one batch<br/>per batch_size scenes"| SPLIT["split the scenes into batches"]
    SPLIT --> LOCAL{"local provider?<br/>ollama · lmstudio · strata"}
    LOCAL -->|"no — cloud"| PAR["thread pool — min(batches, threads) workers<br/>each batch: plan_shots_batch() · LLM call P2<br/>a failed batch is logged<br/>and its scenes drop out of the plan"]
    LOCAL -->|yes| SEQ["one batch after another<br/>each batch: plan_shots_batch() · LLM call P2<br/>a failed batch raises"]

    SINGLE --> MERGE["sort by batch · cap at max_shots<br/>id = 8-character uuid · index = 1..N"]
    PAR --> MERGE
    SEQ --> MERGE
    MERGE --> OUT(["list of shots<br/>saved as shots.json"])

    classDef llm fill:#fde68a,stroke:#b45309,stroke-width:2px,color:#1c1917
    classDef io fill:#ecfccb,stroke:#4d7c0f,color:#1a2e05
    classDef pure fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class SINGLE,PAR,SEQ llm
    class IN,OUT io
    class PREP,DUR,EVEN,NPER,FREE,TUNE,SPLIT,MERGE pure
```

Every batch then runs the routine in diagram 7.

## 7. Flow diagram — shot planning: inside one batch

The batch body is the same whether there is one batch or many: plan, parse, then repair what the checks reject.

```mermaid
flowchart TD
    START(["one batch of scenes"]) --> A1["attempt 1 of 2<br/>load_director_prompt('shots', …)<br/>scenes JSON + instructions<br/>includes expanded · USER_INPUT replaced<br/>the I2VA base include is swapped<br/>for the r2v / t2v base"]
    A1 --> ASK["LLM call P1 (single batch) / P2 (per batch)<br/>provider.ask(prompt, application/json)"]
    ASK --> PARSE["extract_and_repair_json()<br/>strict JSON → json5 → regex repairs<br/>→ pick out complete objects"]
    PARSE --> OK{"got a list<br/>of shot objects?"}
    OK -->|"no — ValueError,<br/>or the director file is missing"| AGAIN{"attempt 1?"}
    AGAIN -->|"yes — retry once, same director"| A2["attempt 2 of 2"]
    A2 --> ASK
    AGAIN -->|no| RAISE["raise — single batch or local: the plan aborts<br/>cloud-parallel: this batch is logged<br/>and its scenes drop out of the plan"]
    OK -->|yes| VALID["ensure_shot_durations() — default, then clamp<br/>music_prompt defaults to an empty string<br/>prompt_kind = r2v · t2v · i2v<br/>validate_video_prompt() on every shot:<br/>required sections · sub-shot numbering<br/>· cut times inside the clip"]
    VALID --> BAD{"any invalid<br/>video_prompt?"}
    BAD -->|yes| P3["LLM call P3 · conditional<br/>video_prompt repair — every invalid shot<br/>of the batch in one call"]
    P3 --> P3V["a fix is applied only when<br/>the corrected prompt re-validates clean"]
    P3V --> COVER
    BAD -->|no| COVER["enforce_dialogue_coverage()<br/>unplaced_dialogue() — scripted lines<br/>that no shot of the scene speaks"]
    COVER --> LOST{"a scene with<br/>unplaced lines?"}
    LOST -->|"no — every narrated story"| REBAL
    LOST -->|"yes — for each such scene"| P4["LLM call P4 · conditional<br/>rewrite that scene's shots<br/>so every line is spoken"]
    P4 --> REWRITE["validate_and_repair_shots() on the rewrite<br/>— can add one more P3 call"]
    REWRITE --> BETTER{"the rewrite places<br/>more lines than before?"}
    BETTER -->|yes| SPLICE["replace the scene's shots<br/>_match_scene_duration() keeps the scene's<br/>planned length and the clip cap"]
    BETTER -->|"no"| KEEP["keep the original shots<br/>log a warning"]
    SPLICE --> REBAL
    KEEP --> REBAL
    REBAL["rebalance_speech_durations() — no LLM<br/>time moves to the clips whose lines need it<br/>scene totals, shot count and order stay as planned"]
    REBAL --> OUT(["the batch's shots<br/>back to the scheduler in diagram 7"])

    classDef llm fill:#fde68a,stroke:#b45309,stroke-width:2px,color:#1c1917
    classDef io fill:#ecfccb,stroke:#4d7c0f,color:#1a2e05
    classDef pure fill:#f1f5f9,stroke:#64748b,color:#0f172a
    classDef fail fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    class ASK,P3,P4 llm
    class START,OUT io
    class RAISE,KEEP fail
    class A1,A2,PARSE,VALID,P3V,COVER,REWRITE,SPLICE,REBAL pure
```

## 8. Sequence diagram — story generation

S1 is drawn in full — request, streaming, logging. The later calls repeat the same wire sequence and are abbreviated.

```mermaid
sequenceDiagram
    participant C as Caller
    participant SE as story_engine.py
    participant DL as director_loader.py
    participant P as LLM provider
    participant API as LLM API

    Note over C,SE: Caller — Web UI<br/>POST /story/generate
    Note over P,API: llm_engine.py · model from models.json<br/>thinking switched off for every call below

    C->>+SE: build_story(idea, director, …)
    SE->>P: get_provider() — new instance
    SE->>P: disable_thinking()
    SE->>SE: pick the master-script director<br/>detect the dialogue language

    SE->>DL: load the master-script prompt
    DL-->>SE: prompt, includes expanded
    Note over SE,DL: missing director → inline fallback<br/>then fill_story_placeholders()

    rect rgb(254, 243, 199)
        Note over SE,API: S1 · always — Pass 1, the master script
        SE->>+P: ask(prompt, application/json)
        Note over P,API: begin_call() and the raw request<br/>are logged to output/logs/
        P->>+API: POST prompt (stream)
        loop SSE chunks
            API-->>P: thought and text deltas
            Note over P,API: printed to the console as they arrive
        end
        API-->>-P: stream done
        Note over P,API: raw response and complete_call() logged
        P-->>-SE: master script, JSON text
    end
    SE->>SE: parse_llm_json()<br/>on failure: master_script = idea<br/>(no repair call)

    SE->>DL: load the story director prompt
    DL-->>SE: prompt, includes expanded
    Note over SE,DL: missing director → inline legacy prompt<br/>input = idea + master script

    rect rgb(254, 243, 199)
        Note over SE,API: S2 · always — Pass 2, scenes from the master script
        SE->>+P: ask(prompt, application/json)
        P->>+API: POST prompt (stream)
        API-->>-P: SSE chunks
        P-->>-SE: story, JSON text
    end

    alt the story JSON parses
        SE->>SE: keep it
    else unparseable
        rect rgb(254, 226, 226)
            Note over SE,API: S3 · conditional — JSON repair
            SE->>+P: ask(repair prompt, application/json)
            P->>+API: POST prompt (stream)
            API-->>-P: SSE chunks
            P-->>-SE: repaired JSON text
        end
        alt still unparseable
            SE-->>C: raise ValueError (nothing saved)
        end
    end

    SE->>SE: merge title and style<br/>Pass 2 wins, Pass 1 fills gaps
    alt target_length given
        SE->>SE: check scene durations<br/>rescale if more than 15% off
        SE->>SE: normalize_scene_ids()
        SE->>SE: finalize_story_dialogue()
    else no target_length
        SE->>SE: finalize_story_dialogue()
    end

    opt movie director — a screenplay with dialogue
        SE->>SE: normalize_scene_dialogue()
        opt the idea names a dialogue language,<br/>the lines came back in another script
            rect rgb(254, 226, 226)
                Note over SE,API: S4 · conditional — dialogue translation
                SE->>+P: ask(translate prompt, application/json)
                P->>+API: POST prompt (stream)
                API-->>-P: SSE chunks
                P-->>-SE: translated story, JSON text
            end
            SE->>SE: per scene: keep translated lines<br/>only if speakers match 1:1
        end
        opt target_length given, and the dialogue<br/>is too sparse or a scene is over-full
            rect rgb(254, 226, 226)
                Note over SE,API: S5 · conditional — dialogue fit repair
                SE->>+P: ask(repair prompt, application/json)
                P->>+API: POST prompt (stream)
                API-->>-P: SSE chunks
                P-->>-SE: repaired story, JSON text
            end
            SE->>SE: _merge_repaired_scenes()<br/>kept only if the fit improved
        end
    end

    SE-->>C: story JSON string → story.json
    deactivate SE
```

## 9. Sequence diagram — shot planning

Shot planning makes one planning call per batch, then at most one repair call per failed check.

```mermaid
sequenceDiagram
    participant C as Caller
    participant SP as shot_planner.py
    participant DL as director_loader.py
    participant P as LLM provider
    participant API as LLM API

    Note over C,SP: Caller — Web UI<br/>POST /shots/replan<br/>story.json passed to the planner as is
    Note over SP,API: thinking at the configured level

    C->>+SP: plan_shots(scenes, shots_director, …)
    SP->>SP: fill missing scene_id labels<br/>canonicalize_scene_cast()<br/>base_override for r2v / t2v
    SP->>SP: build the planning instruction<br/>get_llm_tuning()

    alt one batch — scene count at most batch_size
        rect rgb(254, 243, 199)
            Note over SP,API: P1 · always — the whole plan in one call
            SP->>DL: load the shots director prompt
            DL-->>SP: prompt
            SP->>+P: ask(prompt, application/json)
            P->>+API: POST prompt (stream)
            API-->>-P: SSE chunks
            P-->>-SP: shots, JSON text
        end
    else several batches — one call per batch
        SP->>SP: split the scenes into batches
        Note over SP,API: P2 · once per batch — plan shots
        alt cloud provider — thread pool
            par batch 1 — worker thread
                SP->>+P: ask(prompt, application/json)
                P->>+API: POST prompt (stream)
                API-->>-P: SSE chunks
                P-->>-SP: shots, JSON text
            and batch 2 — worker thread
                SP->>+P: ask(prompt, application/json)
                P->>+API: POST prompt (stream)
                API-->>-P: SSE chunks
                P-->>-SP: shots, JSON text
            and batch N — at most min(batches, threads) at once
                SP->>+P: ask(prompt, application/json)
                P->>+API: POST prompt (stream)
                API-->>-P: SSE chunks
                P-->>-SP: shots, JSON text
            end
        else local provider — one after another
            loop each batch
                SP->>+P: ask(prompt, application/json)
                P->>+API: POST prompt (stream)
                API-->>-P: SSE chunks
                P-->>-SP: shots, JSON text
            end
        end
    end

    Note over SP,API: everything below runs once per batch
    SP->>SP: extract_and_repair_json()<br/>repair_batch_scene_ids()
    alt unparseable, or the director file is missing
        SP->>+P: attempt 2 — same director<br/>ask(prompt, application/json)
        P->>+API: POST prompt (stream)
        API-->>-P: SSE chunks
        P-->>-SP: shots, JSON text
        Note over SP,P: still failing → raise<br/>single batch or local: the plan aborts<br/>cloud-parallel: the batch is logged,<br/>its scenes drop out of the plan
    end

    SP->>SP: ensure_shot_durations()<br/>validate_video_prompt()
    opt some video_prompt is invalid
        rect rgb(254, 226, 226)
            Note over SP,API: P3 · conditional — video_prompt repair
            SP->>+P: ask(repair payload, application/json)
            P->>+API: POST prompt (stream)
            API-->>-P: SSE chunks
            P-->>-SP: position + corrected prompt, per shot
        end
        SP->>SP: apply a fix only when<br/>it re-validates clean
    end

    SP->>SP: enforce_dialogue_coverage()
    loop for each scene whose scripted lines<br/>are not all spoken
        rect rgb(254, 226, 226)
            Note over SP,API: P4 · conditional — rewrite the scene's shots
            SP->>+P: ask(scene + script + current shots, application/json)
            P->>+API: POST prompt (stream)
            API-->>-P: SSE chunks
            P-->>-SP: rewritten shots, JSON text
        end
        SP->>SP: validate_and_repair_shots()<br/>on the rewrite<br/>— can add one more P3 call
        alt the rewrite places more lines
            SP->>SP: splice it in<br/>keep the scene's length
        else
            SP->>SP: keep the original shots
        end
    end

    SP->>SP: rebalance_speech_durations()<br/>no LLM
    SP->>SP: sort by batch · cap at max_shots<br/>id + index
    SP-->>C: list of shots → shots.json
    deactivate SP
```

## 10. Web UI entry points

The story builders and the shot planner are shared by all web entry points.

| Step | Web UI |
|------|--------|
| Story | `POST /api/projects/ID/story/generate` calls `build_story`, `build_story_then_vs_now` or `build_story_asmr_glass_cutting`, then `save_story`. ThenVsNow and ASMR projects also build their story inside project creation (`project_service.create_project`) |
| Shot planning | `POST /api/projects/ID/shots/replan` → `replan_shots` → `plan_shots` in a worker thread, for the whole story or one scene (`scene_id`) — `story.json` is passed to the planner as is |
| Planning mode | Scenes keep their `scene_duration`, so duration-driven planning applies; max shots / shots-per-scene come from the project settings |

After planning, the web path merges the shots' prop names into `story.props` (`sync_story_props`) and re-attaches the characters' reference images to the new shots.


> **Scene-id convention:** `scene_id` is a stable text label, not an array
> position. New projects label scenes `"1"`, `"2"`, … (1-based); legacy
> projects keep their stored 0-based numbers. Labels are assigned once at
> story creation (`assign_scene_ids`) and never renumbered afterwards —
> `normalize_scene_ids` only fills missing or duplicate labels. Everything
> downstream (shots, backgrounds `background_<tag>`, narration/music
> `scene_<tag>_…`) joins by value and derives file names via
> `core.scene_ids.scene_file_tag` (numeric labels zero-pad to three digits:
> `0`→`000`, `"1"`→`001`, `"A"`→`A`).
