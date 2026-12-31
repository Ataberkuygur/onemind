# OneMind

**Tell one AI. They all know. And your decision never gets mixed up with their guess.**

[Türkçe](README.tr.md)

You tell Claude on Tuesday that Poppy goes out on Friday. Claude suggests Monday, you do not answer. On Thursday you ask Codex:

> **You:** When does Poppy launch, and how do you know?
>
> **Codex:** Friday. You decided it on 22 December ("we go out on Friday"). There is a newer entry that says Monday, but it was only an assistant's proposal and you never confirmed it.

A plain memory keeps the latest text. OneMind keeps the evidence. A guess of the AI does not replace your word.

![The browser view of one project: the current price with the old one struck through, who said it and when, and an unconfirmed proposal out of focus](docs/web-en.png)

## What it does

- **Every fact has a source.** You said it, you decided it, it was read in a file, or the AI guessed it. The old value stays as history.
- **Your words are checked.** In Claude Code and Codex, a quote stored as yours is looked up in what you really typed, or answered when Claude Code asked you. If it is not there, the fact is marked and counts as a guess.
- **One memory for all your programs.** Claude Code, Codex, Claude Desktop, Cursor, or any other MCP client.
- **Goes on where you stopped.** Say "continue" in a new conversation, in another program or on another computer. It knows what is done, what failed and what comes next. If more than one thing is open, it asks which.
- **No handoffs.** Close a window that has grown too long, open a new one and say "go on with the logo". It finds that conversation, also one that was cut off in the middle, and looks lost details up in its original.
- **Open conversations stay up to date.** Change a price in Codex, and the Claude window that has been open since the morning knows it with your next message.
- **Learns from "not like that".** It puts it right, then asks whether that should hold from now on. After your yes every program knows.
- **Holds you to your decisions.** Ask for something you once ruled out, and it tells you before it starts.
- **One memory on all your computers.** `onemind sync other-computer`, once. From then on they keep each other up to date, directly, without a cloud.
- **Go on with a conversation on your other computer.** Begun with Claude Code on the laptop, continued on the desktop, with all that was said. `onemind sync other-computer --conversations`, once.
- **Speaks by itself, and only when needed.** In Claude Code and Codex, name a project and the AI gets what holds in it, first what your message is about, once per conversation. Any other message gets a note only when one clearly fits.
- **Found in other words too.** The AI that saves something also writes down the words you may ask with later: the everyday word, the purpose, the other language. `onemind enrich` does the same for notes you already have.
- **Knows your day.** Ask "what do I have tomorrow?" or "what is on this week?" in Claude Code or Codex and get the dated tasks of all projects.
- **Knows where things stand.** Say "where do we stand?" and get what was decided, finished and left open since your last long break, in every conversation and on every computer. "What changed since yesterday evening?" and "what did we decide last week?" work too.
- **Knows how you want things.** "Keep my mails short, start with Hi" opens every conversation in Claude Code and Codex; other programs get it when they ask OneMind.
- **You have the last word.** `onemind web` shows what was saved today. Change it, take it back, or add a fact yourself. A guess stays out of focus until you confirm it.
- **Goes along to your phone.** Copy a project as text into ChatGPT, Gemini or any other app that cannot connect. Nothing private is in it.
- **Private notes stay locked.** OneMind's tools give the AI no way to open them. You do that, in a terminal, for a few minutes.
- **Your files, plain.** Notes are Markdown, facts are lines of text. Open the folder in Obsidian or any editor.
- **Not empty on the first day.** `onemind import` brings in what Claude Code and Codex already wrote down about your work, after your yes. It counts as an AI's note, not as your word.
- **No keys in the memory.** Text with an API key, an access token or a private key in one of the well-known forms is not saved.
- **Small.** No account, no cloud service of its own, no model to download, no background service (only if you let conversations go along to another computer, a Mac looks for new ones every two minutes). One dependency.

## Install

You need [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/Ataberkuygur/onemind
```

```bash
onemind setup
```

`setup` creates `~/OneMind` and connects the AI programs it finds. It copies each settings file it edits itself; Claude Code and Codex add the server with their own commands. Restart them. In Codex, type `/hooks` once and trust the two OneMind hooks; Codex runs nothing new without your word. Then tell one program:

> Poppy costs 100 euros, I decided it today.

and ask another one: "What does Poppy cost?" `onemind doctor` shows which program really came to the memory, and when.

To update, run `onemind update`. Your AI programs may stay open; each uses the new version after its next start. Version 1.3.0 and older do not know this command: close the AI programs and run the first command again with `--force`, once.

## Commands

| | |
|---|---|
| `onemind web` | see, correct and add facts and tasks in the browser, read notes, empty the inbox. It runs until you close it, for this computer only |
| `onemind brief poppy` | one project as text, to paste into an AI that is not connected |
| `onemind add "a thought or a link"` | put something in the inbox |
| `onemind search kombi` | search notes and facts |
| `onemind facts poppy --history` | every value, who said it and when |
| `onemind due` | open tasks due today or earlier |
| `onemind import` | bring in what Claude Code and Codex remember by themselves on this computer; asks first |
| `onemind import export.zip` | bring in conversations exported from ChatGPT or Claude; `onemind search --history` finds them |
| `onemind enrich` | let Claude or Codex add search words to the notes you already have. It asks first; private notes stay out |
| `onemind unlock 15` / `onemind lock` | open private notes to the AI for 15 minutes / close them |
| `onemind sync anna@192.168.1.20` | one memory on two computers, see below |
| `onemind backup` | make a checked backup of notes and facts (not of attachments); one is made by itself on every day that an AI program uses OneMind |
| `onemind restore backup.zip new-folder` | unpack one into an empty folder |
| `onemind doctor` | check everything |
| `onemind update` | install the newest version |
| `onemind remove` | disconnect the programs; your notes stay |

Use another folder, such as an Obsidian vault, with `onemind --home /path/to/folder setup`. Your AI programs then use it; in the terminal give the same `--home`, or set `ONEMIND_HOME`. Notes live in its `notes` folder, or in the one named in `onemind.toml`:

```toml
notes = "."               # read the whole folder
unlabelled = "private"    # hide every note that has no `scope`
```

## Help at the right moment

In Claude Code and Codex, OneMind watches for these moments and tells the AI what to do. You never have to say "save this".

| When | What happens |
|---|---|
| you begin with "continue" or "where were we" | it takes up the work that you name, or the only one of this folder; otherwise it asks which one, by name, and never guesses |
| a long conversation is shortened by the program | the AI is told to look a lost detail up in the original before it guesses |
| you stop, or every few messages | the AI writes down where the work stands |
| you correct how it works, or ask for something that could be a habit | it asks: from now on, only here or everywhere? Without "always", "from now on" or your yes, no general preference is saved |
| you ask for what you have decided against | it says so first, with the date |
| something changes elsewhere while a conversation is open | with your next message this conversation learns the new value, once |
| you say thanks and something is long overdue | one question, once a day at most: is this still open? |
| you explain the same work for the third time | it offers to keep it as a recipe. After that the name is enough |
| you say "keep this folder for Poppy only" | in that folder, and in every folder inside it, nothing of other clients or projects comes up, not even in a search, unless you ask for them. It holds on your other computers too, where a folder of that name is |
| you ask "what can I do with OneMind?" | it answers with sentences to try, made from your own work |

Nothing becomes lasting in these moments without your yes, except the note on where work stands. To see a third explanation, OneMind keeps short fingerprints of the words of your last 300 longer messages on this computer, outside the memory folder.

## Several computers

Install OneMind on both and run `onemind setup` on both. Then, on one of them, give the other as you would to `ssh`:

```bash
onemind sync anna@192.168.1.20
```

This makes both memories the same and remembers the other computer. Afterwards it happens in the background, a few seconds after your AI saves something and when you write to it. Do it from one computer for each of the others, and all share one memory. `onemind doctor` shows when it last worked, `onemind sync --stop` ends it.

- It needs `ssh` to that computer without a password (a key). On the Mac turn on *Remote Login*, on Windows install *OpenSSH Server*. The files go from one computer to the other, encrypted, and nowhere else. If one is off, it catches up later.
- The computer where you ran the command starts every sync. What is saved on the other one arrives when you next write to an AI here.
- A computer that you connect is one you trust: `ssh` lets the one where you ran the command do anything on the other.
- With `--conversations`, those with Claude Code of the last three days that are not archived come along, in both directions; on a Mac every two minutes. The desktop app shows new ones when it starts or when you change the account; in a terminal, `claude --resume` has them at once. Files that you worked on stay where they are, and so do conversations with Codex. If one went on in both computers, each keeps its own. If its window stayed open here while you went on there, the AI hears with your next message what was said there; the window itself does not show it. Whatever was said in them goes along, also from private notes.
- Facts from both sides are joined. If a note changed on both, both versions stay. A note deleted on one is moved to `deleted` in the backups folder of the other.
- Private notes go along and stay locked there. Attachments and `onemind.toml` do not go along.

## How truth is decided

1. A fact is a subject, a key and a value: `Poppy / price: 120 euros`.
2. Nothing is overwritten. Each new value is one more line, with its source and date.
3. Your words and decisions weigh most, then what was read in a source, then the AI's guesses and proposals.
4. A newer value wins only if its source is at least as strong. Otherwise it is shown as not confirmed.

The answer does not depend on the order in which the lines arrive, so all your computers reach the same truth.

## Privacy and limits

- OneMind sends nothing anywhere, except to your own computers if you connect them with `onemind sync`, and to the AI program that you let read your notes with `onemind enrich`. What your AI reads from it goes to that AI's provider, like the rest of your conversation.
- A note is private if it is in a folder called `private` (or `özel`), has the tag `#private` (or `#özel`), or has the line `private: true` at the top, before its text. If the top of a note cannot be read, it is treated as private.
- Links on the disk (symlinks) inside the notes folder are not followed.
- **The lock covers OneMind's own tools.** Your files are not encrypted. An AI program that may read any file or run any command on your computer can do what you can, including opening the folder. Use disk encryption, and deny that program access to the folder if this matters to you.
- The AI labels who said a thing. Claude Code and Codex let OneMind check a quote against your last 100 messages. These, and the beginning of your last message in each of the last 200 conversations (for follow-up questions, with its name, folder and the place of its file), are kept on your computer, outside the memory folder. What you answer when Claude Code shows you a question with choices counts as well; it is read in the file that Claude Code keeps of the conversation. A ✓ means that you typed or chose those words, not that the AI understood them. Other programs do not offer this, so there a wrong label can go unnoticed. The source is always shown.
- To look into an earlier conversation, OneMind reads the file that Claude Code or Codex keeps on this computer anyway. It does not copy it, sends it to no other computer unless you asked for that with `onemind sync --conversations`, and shows a program only its own conversations. When the program has deleted the file, only the saved facts and notes are left. "Continue" offers the conversations of the last 14 days; in Claude Code also those from before OneMind was installed or from another account on this computer.
- If the folder is moved or its drive is missing, OneMind says so and saves nothing, instead of starting an empty memory.
- Keys are recognised by their shape (OpenAI, Anthropic, GitHub, GitLab, AWS, Google, Slack, Stripe, Hugging Face, npm, JWT, PEM). A password in plain words has no shape and is not recognised; `onemind import` replaces a key it finds with `[key removed]`. A key in a file that you write yourself stays there.
- Search matches words, word endings, typos and spelling by ear, in Turkish and English, and the words that an AI added when it saved the note. A question that shares no word with any of these is still often missed.

## Measured

Up to 760 invented Turkish notes and 303 questions that were not used to tune the search (the sets `closed` and `last`), asked through the hook that a real message goes through, on 29 December 2026.

| What is added to a message by itself | OneMind 1.6 |
|---|---|
| right note first | 63% |
| right note in the first three | 72% |
| stays silent when no note is needed | 90% |
| text added, characters | 573 |

When the AI searches by itself, with two wordings, the right note is among the first three for 95% of 149 questions; without the words that an AI adds when it saves, for 87%. These questions were also used to tune the search.

With about 1,000 notes and 600 facts a message waits less than 0.1 seconds for OneMind on a busy Windows laptop, because Claude Code (2.1.328 or later) and Codex (0.177 or later) ask the OneMind that is open already. In version 1.6 it was 0.4 seconds, in 1.5 it was 1.4. Set up by an older version? Close both, run `onemind setup` once, and open them again.

A note counts as right if the question set names it as the answer or as useful too. [`bench/turkish_search.py`](bench/turkish_search.py) repeats the measurement and says where the questions come from.

Does it save without being told? In three invented conversations of 26 messages each (Claude Code, twice with Opus and once with Sonnet, working on a small website), ten decisions, dates, tasks and open ideas were mentioned in passing, never with "save this". All ten were saved each time. Codex had saved only one of ten; since OneMind says it more clearly at the start, it saved all ten in three shorter runs (14 messages) of the same conversation. That is a small test by the author, and the wording was improved on this very conversation: the AI decides what to save, so it can miss something. `onemind web` shows what was saved today.

## Development

```bash
uv sync
```

```bash
uv run pytest
```

MIT licence. The browser view uses the [Geist](https://github.com/vercel/geist-font) typeface (SIL Open Font License, [text](src/onemind/geist-OFL.txt)).
