# Social posts: design

Writes LinkedIn posts in your voice about business growth, AARRR and product. You keep rough notes and pick the ideas you like, and it gives you finished drafts to post yourself.

**Status, 25 December 2026:** both rounds are agreed and the first version is built. The voice still has to be chosen from `voice-options/`.

## Agreed

| Decision | Why |
| --- | --- |
| Posts come from you as a person, on your own profile | Growth and product lessons are more believable from a person than from a company page |
| Readers build and grow products: founders, product managers, growth marketers | AARRR is already their language |
| The goal is to become known for these topics, with no selling in the posts at first | Trust comes before any offer |
| LinkedIn only, in English | One platform's length, layout and opening style to get right first |
| Each post teaches one idea and backs it with a real example | Without an example it reads like a textbook definition |
| The example comes from your notes, or from a public case with a source link | You can check every claim before posting |
| It stops at drafts, and you post by hand | It needs no logins, and no bad post can go out by itself |
| It is a Claude Code skill, not a standalone app | It's the quickest way to find out whether the posts sound like you |
| It uses only what you give it and public web pages, never connected accounts or company documents | You asked for a fresh start |
| Everything lives in this folder | It stays apart from the rest of the repo |
| You share learnings in bulk, many lines at a time, whenever you like | The harness splits them into notes, so you don't have to organise anything |
| The voice is picked from three versions of one post, then refined by your edits | There were no writing samples to learn from |
| One run makes three text-only posts, one per topic | Images can come once the writing works |
| You step in twice: pick 3 of about 6 ideas, then approve, edit or reject the drafts | It saves writing posts you'd throw away |
| Scripts check each draft, then a separate reviewer reads it, with at most two rewrites | A draft that still fails is shown with the problem noted |
| Notes are private unless marked public | Names and exact numbers stay out of posts |
| It learns from your edits, and from views and comments you enter weekly | A new rule is saved only if you agree |

## How topics are told apart

The lesson decides, not the subject.

- **Business growth:** choices about the whole business, such as pricing, positioning and channels.
- **AARRR:** moving or measuring one stage: acquisition, activation, retention, referral or revenue.
- **Product:** what to build, and why.

## Layout

```
social-posts/
  HOW-TO-USE.md    how to use the harness, step by step
  inbox.md         paste learnings here in bulk (kept out of git)
  notes.md         the same learnings, one block each (kept out of git)
  voice.md         how you write
  voice-options/   one post in three voices, to choose from
  rules.md         writing rules, rules learned from your edits, banned words
  drafts/          one file per post; first/ keeps the version you were first shown
  .claude/skills/write-posts/   the command, its steps and its check script
```

To run it, open Claude Code inside `social-posts/` and type `/write-posts`. If you start Claude Code in the main project folder instead, the command loads only once Claude works on a file in here.

## Not in the first version

Automatic posting, other platforms, images and carousels, and posts that sell something.
