// The staging test inbox (support/inbox.ts): MIME parsing, link extraction and message matching against a stubbed S3
// client. Nothing here reaches AWS.
import { DeleteObjectCommand, GetObjectCommand, ListObjectsV2Command } from "@aws-sdk/client-s3";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  decodeEncodedWords,
  decodeQuotedPrintable,
  inboxSettings,
  linkIn,
  parseMime,
  S3Inbox,
  type S3Like,
} from "./inbox";
import { domainWorkspaceName, mailDomain, testEmail } from "./people";

const CRLF = (s: string) => s.replace(/\r?\n/g, "\r\n");

/** A message as SES stores it: its Received header first, then Supabase Auth's multipart/alternative email. */
function authEmail(to: string, opts: { link?: string; date?: string } = {}) {
  const link = opts.link ?? "https://abc.supabase.co/auth/v1/verify?token=pkce_1234&type=recovery&redirect_to=https://staging.nutrivo.ai/auth/callback";
  const qpHtml = `<p>Reset your password</p><p><a href=3D"${link.replace(/&/g, "&amp;")}">Choose a new password</a></p>`;
  // A quoted-printable line is at most 76 characters: split it with soft breaks, as a mailer does.
  const wrapped = qpHtml.match(/.{1,70}/g)!.join("=\n");
  return CRLF(`Return-Path: <010201@eu-central-1.amazonses.com>
Received: from e226-55.smtp-out.eu-central-1.amazonses.com (e226-55.smtp-out.eu-central-1.amazonses.com [23.251.226.55])
 by inbound-smtp.eu-west-1.amazonaws.com with SMTP id abc123
 for ${to};
 Mon, 01 Dec 2026 02:14:05 +0000 (UTC)
X-SES-Spam-Verdict: PASS
X-SES-Virus-Verdict: PASS
From: Nutrivo <noreply@nutrivo.ai>
To: ${to}
Subject: =?UTF-8?B?UmVzZXQgeW91ciBOdXRyaXZv?= =?UTF-8?Q?_password_=E2=80=94_now?=
Date: ${opts.date ?? "Mon, 01 Dec 2026 02:14:04 +0000"}
MIME-Version: 1.0
Content-Type: multipart/alternative; boundary="b1=_xyz"

This is a multi-part message in MIME format.
--b1=_xyz
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: base64

${Buffer.from(`Reset your password: ${link}\nGrüße, Nutrivo\n`).toString("base64").match(/.{1,76}/g)!.join("\n")}
--b1=_xyz
Content-Type: text/html; charset="utf-8"
Content-Transfer-Encoding: quoted-printable

${wrapped}
--b1=_xyz--
epilogue that is not a part
`);
}

describe("MIME parsing", () => {
  it("decodes quoted-printable: soft line breaks, =XX bytes and UTF-8", () => {
    expect(new TextDecoder().decode(decodeQuotedPrintable("a=3Db=\r\nc =E2=80=94 d=\ne"))).toBe("a=bc — de");
    expect(new TextDecoder().decode(decodeQuotedPrintable("50=25 off, = not a code"))).toBe("50% off, = not a code");
  });

  it("decodes RFC 2047 words in B and Q, and joins adjacent ones", () => {
    expect(decodeEncodedWords("=?UTF-8?B?R3LDvMOfZQ==?= =?utf-8?q?_aus_K=C3=B6ln?=")).toBe("Grüße aus Köln");
    expect(decodeEncodedWords("Plain subject")).toBe("Plain subject");
  });

  it("reads recipients, subject, date and both bodies of a multipart message, and skips the epilogue", () => {
    const mail = parseMime(Buffer.from(authEmail("A07-Main-1a2b3c4d@test-mail.nutrivo.ai")));
    expect(mail.recipients).toEqual(["a07-main-1a2b3c4d@test-mail.nutrivo.ai"]);
    expect(mail.subject).toBe("Reset your Nutrivo password — now");
    expect(mail.date?.toISOString()).toBe("2026-12-01T02:14:04.000Z");
    expect(mail.text).toContain("Grüße, Nutrivo");
    expect(mail.html).toContain('href="https://abc.supabase.co/auth/v1/verify?token=pkce_1234&amp;type=recovery');
    expect(mail.html).not.toContain("=\r\n");
    expect(mail.text + mail.html).not.toContain("epilogue");
  });

  it("finds the envelope recipient in SES's Received header when To does not name it (Bcc)", () => {
    const raw = authEmail("bcc-1@test-mail.nutrivo.ai").replace("To: bcc-1@test-mail.nutrivo.ai", "To: undisclosed-recipients:;");
    expect(parseMime(raw).recipients).toEqual(["bcc-1@test-mail.nutrivo.ai"]);
  });

  it("reads a single-part message with no transfer encoding", () => {
    const mail = parseMime("To: \"Erik\" <erik-1@test-mail.nutrivo.ai>, other@test-mail.nutrivo.ai\nSubject: Hi\n\nOpen https://staging.nutrivo.ai/invite/AbC_12-x now\n");
    expect(mail.recipients).toEqual(["erik-1@test-mail.nutrivo.ai", "other@test-mail.nutrivo.ai"]);
    expect(mail.html).toBe("");
    expect(linkIn({ HTML: mail.html, Text: mail.text }, "invite")).toBe("https://staging.nutrivo.ai/invite/AbC_12-x");
  });

  it("skips attachments and finds parts inside nested multiparts", () => {
    const raw = CRLF(`To: s-1@test-mail.nutrivo.ai
Content-Type: multipart/mixed; boundary=outer

--outer
Content-Type: multipart/alternative; boundary=inner

--inner
Content-Type: text/html; charset=utf-8

<a href="https://staging.nutrivo.ai/share/TOKEN_1">Open the report</a>
--inner--
--outer
Content-Type: text/plain
Content-Disposition: attachment; filename=notes.txt

not the body
--outer--
`);
    const mail = parseMime(raw);
    expect(mail.text).toBe("");
    expect(linkIn({ HTML: mail.html, Text: mail.text }, "share")).toBe("https://staging.nutrivo.ai/share/TOKEN_1");
  });
});

describe("links, the same patterns as the Mailpit helpers", () => {
  it("takes the Auth verify link from the HTML with &amp; undone, else from the text", () => {
    const mail = parseMime(authEmail("x@test-mail.nutrivo.ai"));
    const link = linkIn({ HTML: mail.html, Text: mail.text }, "verify")!;
    expect(link).toBe("https://abc.supabase.co/auth/v1/verify?token=pkce_1234&type=recovery&redirect_to=https://staging.nutrivo.ai/auth/callback");
    expect(linkIn({ HTML: "", Text: mail.text }, "verify")).toBe(link);
    expect(linkIn({ HTML: "<p>nothing</p>", Text: "nothing" }, "verify")).toBeNull();
  });

  it("finds invitation, share and supplier links", () => {
    expect(linkIn({ HTML: '<a href="https://s.example/invite/a-b_C">x</a>', Text: "" }, "invite")).toBe("https://s.example/invite/a-b_C");
    expect(linkIn({ HTML: "", Text: "https://s.example/supplier/Zz9" }, "supplier")).toBe("https://s.example/supplier/Zz9");
    expect(linkIn({ HTML: '<a href="https://s.example/share/T1">x</a>', Text: "" }, "invite")).toBeNull();
  });
});

/** A stubbed S3 bucket: objects by key, with their LastModified, and every command it was sent. */
function bucket(objects: Record<string, { body: string; at: Date }>, pageSize = 2) {
  const sent: string[] = [];
  const client: S3Like = {
    async send(command) {
      if (command instanceof ListObjectsV2Command) {
        const { Bucket, Prefix, ContinuationToken } = command.input;
        expect(Bucket).toBe("nutrivo-staging-test-mail");
        sent.push(`list ${ContinuationToken ?? ""}`.trim());
        const keys = Object.keys(objects).filter((k) => k.startsWith(Prefix ?? "")).sort();
        const start = ContinuationToken ? Number(ContinuationToken) : 0;
        const page = keys.slice(start, start + pageSize);
        const more = start + pageSize < keys.length;
        return {
          Contents: page.map((Key) => ({ Key, LastModified: objects[Key].at })),
          IsTruncated: more,
          NextContinuationToken: more ? String(start + pageSize) : undefined,
        };
      }
      if (command instanceof GetObjectCommand) {
        const key = command.input.Key!;
        sent.push(`get ${key}`);
        if (!objects[key]) throw Object.assign(new Error("gone"), { name: "NoSuchKey" });
        const bytes = Buffer.from(objects[key].body);
        return { Body: { transformToByteArray: async () => new Uint8Array(bytes) } };
      }
      if (command instanceof DeleteObjectCommand) {
        sent.push(`delete ${command.input.Key}`);
        delete objects[command.input.Key!];
        return {};
      }
      throw new Error("unexpected command");
    },
  };
  return { client, sent, objects };
}

describe("S3Inbox", () => {
  const since = new Date("2026-12-01T02:00:00Z");
  const at = (min: number) => new Date(since.getTime() + min * 60_000);
  const erik = "t107-erik-1a2b3c4d@test-mail.nutrivo.ai";

  it("matches by recipient, newest first, pages the listing, and fetches each object once", async () => {
    const b = bucket({
      "inbox/AMAZON_SES_SETUP_NOTIFICATION": { body: "Subject: setup\n\nok", at: at(-600) },
      "inbox/old": { body: authEmail(erik), at: at(-10) }, // before the run: never fetched
      "inbox/m1": { body: authEmail(erik, { link: "https://abc.supabase.co/auth/v1/verify?token=first" }), at: at(1) },
      "inbox/m2": { body: authEmail("someone-else@test-mail.nutrivo.ai"), at: at(2) },
      "inbox/m3": { body: authEmail(erik.toUpperCase(), { link: "https://abc.supabase.co/auth/v1/verify?token=second" }), at: at(3) },
      "other/m4": { body: authEmail(erik), at: at(4) },
    });
    const inbox = new S3Inbox(b.client, "nutrivo-staging-test-mail", since);
    const found = await inbox.messagesTo(erik);
    expect(found.map((m) => m.key)).toEqual(["inbox/m3", "inbox/m1"]);
    expect(b.sent.filter((s) => s.startsWith("list"))).toEqual(["list", "list 2", "list 4"]);
    expect(b.sent).not.toContain("get inbox/old");
    expect(b.sent).not.toContain("get other/m4");
    await inbox.messagesTo(erik);
    expect(b.sent.filter((s) => s === "get inbox/m1")).toHaveLength(1);
  });

  it("consumes the newest message, deletes every message to that address, and still counts them", async () => {
    const b = bucket({
      "inbox/m1": { body: authEmail(erik, { link: "https://abc.supabase.co/auth/v1/verify?token=first" }), at: at(1) },
      "inbox/m2": { body: authEmail("someone-else@test-mail.nutrivo.ai"), at: at(2) },
      "inbox/m3": { body: authEmail(erik, { link: "https://abc.supabase.co/auth/v1/verify?token=second" }), at: at(3) },
    });
    const inbox = new S3Inbox(b.client, "nutrivo-staging-test-mail", since);
    expect(await inbox.countTo(erik)).toBe(2);
    const newest = await inbox.consumeNewest(erik);
    expect(linkIn({ HTML: newest!.mail.html, Text: newest!.mail.text }, "verify")).toBe("https://abc.supabase.co/auth/v1/verify?token=second");
    expect(Object.keys(b.objects)).toEqual(["inbox/m2"]);
    expect(await inbox.countTo(erik)).toBe(2); // a third email is what `count = 3` waits for, as with Mailpit
    b.objects["inbox/m5"] = { body: authEmail(erik), at: at(5) };
    expect(await inbox.countTo(erik)).toBe(3);
    expect(await inbox.consumeNewest("nobody@test-mail.nutrivo.ai")).toBeNull();
  });

  it("never hands a test a message SES did not pass: a forged one to a test address is ignored", async () => {
    const forged = authEmail(erik, { link: "https://evil.example/steal" }).replace(/X-SES-Spam-Verdict: PASS\r?\n/, "X-SES-Spam-Verdict: FAIL\r\n");
    const unscanned = authEmail(erik).replace(/X-SES-(Spam|Virus)-Verdict: PASS\r?\n/g, "");
    const b = bucket({ "inbox/f1": { body: forged, at: at(1) }, "inbox/f2": { body: unscanned, at: at(2) } });
    const inbox = new S3Inbox(b.client, "nutrivo-staging-test-mail", since);
    expect(await inbox.messagesTo(erik)).toEqual([]);
    expect(await inbox.consumeNewest(erik)).toBeNull();
  });

  it("passes over an object another worker deleted between the listing and the read", async () => {
    const b = bucket({ "inbox/m1": { body: authEmail(erik), at: at(1) } });
    const realSend = b.client.send.bind(b.client);
    b.client.send = async (command) => {
      if (command instanceof GetObjectCommand) delete b.objects["inbox/m1"];
      return realSend(command);
    };
    const inbox = new S3Inbox(b.client, "nutrivo-staging-test-mail", since);
    expect(await inbox.messagesTo(erik)).toEqual([]);
  });
});

describe("settings and the test domain", () => {
  afterEach(() => vi.unstubAllEnvs());
  const staging = {
    TEST_MAIL_BUCKET: "nutrivo-staging-test-mail",
    TEST_MAIL_REGION: "eu-west-1",
    TEST_MAIL_DOMAIN: "test-mail.nutrivo.ai",
    TEST_MAIL_AWS_ACCESS_KEY_ID: "stub-key-id",
    TEST_MAIL_AWS_SECRET_ACCESS_KEY: "stub-secret",
  };

  it("needs all five settings", () => {
    expect(inboxSettings(staging)?.domain).toBe("test-mail.nutrivo.ai");
    for (const name of Object.keys(staging)) expect(inboxSettings({ ...staging, [name]: "" }), name).toBeNull();
  });

  it("addresses are at TEST_MAIL_DOMAIN only with the S3 inbox and without Mailpit", () => {
    vi.stubEnv("MAILPIT_URL", "");
    vi.stubEnv("INBUCKET_URL", "");
    for (const [k, v] of Object.entries(staging)) vi.stubEnv(k, v);
    expect(mailDomain()).toBe("test-mail.nutrivo.ai");
    expect(testEmail("a01-main")).toMatch(/^a01-main-[0-9a-f]{8}@test-mail\.nutrivo\.ai$/);
    expect(domainWorkspaceName()).toBe("Test Mail");
    vi.stubEnv("MAILPIT_URL", "http://127.0.0.1:54324");
    expect(mailDomain()).toBe("example.test");
    expect(domainWorkspaceName()).toBe("Example");
    vi.stubEnv("MAILPIT_URL", "");
    vi.stubEnv("TEST_MAIL_AWS_SECRET_ACCESS_KEY", "");
    expect(testEmail("a01-main")).toMatch(/@example\.test$/);
  });
});
