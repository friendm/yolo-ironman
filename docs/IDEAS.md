# Ideas

Business ideas parked for later. Each has the reasoning so far and the next step if we pick it up.

## Professional email for subscribers (referral revenue)

_Added 2026-12-16. Status: parked._

**Who it's for.** Subscribers who chase contractors: sales reps, suppliers and subs who use New Pulls leads to
cold-email the contractor who just pulled a permit. Many sign up with Gmail, Yahoo or Hotmail addresses.

**Why it helps them.** Mail from `jake@acmesupply.com` gets opened by a contractor who doesn't know them;
`acmesupply.jake@gmail.com` gets ignored. Gmail and Yahoo also reject or spam-folder mail from domains without
SPF, DKIM and DMARC, and a personal Gmail sending cold email gets throttled. Serious senders often use a
separate outreach domain so their main one stays clean.

**Decision so far: refer, don't resell.** The owner doesn't want to be responsible when a subscriber's email
breaks, so the provider does billing and support and we earn referral fees.

- Google Workspace can't be white-labelled: users always sign in to Google. Reselling it means joining
  Google's partner programme or a distributor and giving first-line support, for roughly $1–2 per user per
  month. Not worth it at our size.
- White-label hosts (Zoho Workplace reseller, OpenSRS, Migadu, Purelymail) would let us sell "New Pulls
  Mail" on costs of about $1–3 a mailbox, but we'd own billing and support. Same problem.

**Referral programmes to use** (check current terms when signing up; these figures came from undated pages):

| Programme | Pays | Notes |
|---|---|---|
| [Google Workspace Referral](https://workspace.google.com/intl/en_us/referral-program/) | One-time, per user (US): ~$8 Starter, $15 Standard, $23 Plus | Up to 200 users/year, 100 per customer; up to 100 discount codes a year. Higher-paying affiliate tier at about 100+ users/year. |
| [Zoho affiliate](https://zoho.com/affiliate) | 15% of sales for the first 12 months, 18–20% at higher tiers | Cheaper email option. |
| [Instantly affiliate](https://www.instantly.ai/affiliate) | Monthly commission while the customer stays, 20% rising to 30–40% | Cold-email sending tool; fits the "chasing contractors" use. Probably the biggest earner over time. |

**What we'd build.**

1. A "Look professional when you pitch contractors" page: why your own domain matters, the Google Workspace
   link with a discount code, Zoho as the cheaper option, Instantly for sending at volume.
2. Show it only to subscribers on free email domains (account email), as a banner on their account page and
   a line in the digest footer.
3. Track clicks using the sponsor ads' click tracking.
4. A disclosure ("We may earn a referral fee"), which the FTC requires.
5. Referral links come from Railway variables (e.g. `REFERRAL_GOOGLE_WORKSPACE_URL`); a link that isn't set
   doesn't show.

**Optional add-on.** A "Pro Outreach" plan (~$15–25/month) that we price ourselves: earlier lead alerts, pitch
templates per lead type, exports, plus the referral perks. We keep the whole price, and email support stays
with the provider.

**Before building, measure demand.** In the Railway console for `yolo-ironman`:

```
python manage.py shell -c "
from accounts.models import User
free=('gmail.com','yahoo.com','hotmail.com','outlook.com','aol.com','icloud.com','live.com','msn.com','comcast.net','att.net')
u=User.objects.filter(is_active=True)
f=[x for x in u if x.email.rsplit('@',1)[-1].lower() in free]
print(len(f),'of',u.count(),'subscribers use free email')"
```

**Owner's manual steps if we go ahead:** sign up for the referral programmes, then add the links as Railway
variables.
