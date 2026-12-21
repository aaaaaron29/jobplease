# Privacy Policy

Last updated: 2026-12-21

Job Tracker (`jobplease`) is self-hosted, single-user software. Each instance is run by one person (its owner) for their own job search, has no accounts other than the owner's, and is not offered as a service. This policy describes what an instance does with Gmail data.

## Gmail data

- **Scope:** read-only access to one Gmail account (`gmail.readonly`). The app cannot send, delete, label, or modify email.
- **What is read:** messages are checked for job-application updates such as confirmations, rejections, assessments, interviews, and offers.
- **What is stored:** message ID, thread ID, received time, sender, subject, and the fields extracted from the message (company, role, event type, confidence). Full message bodies are not stored.
- **Processing:** to classify a message, its text is sent to the Anthropic API. Anthropic's commercial terms apply, under which API inputs are not used to train models.
- **Storage location:** a private SQLite database on infrastructure controlled by the owner, with private backups.
- **Sharing:** Gmail data is not sold, shared with third parties, or used for advertising. It is used only to keep the owner's job tracker up to date.

Use of information received from Google APIs follows the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## Revoking access

Access can be revoked at any time at <https://myaccount.google.com/permissions>. Deleting the database removes all stored data.

## Contact

The owner of the instance, at the support email shown on its Google OAuth consent screen. Questions about the software itself: open an issue on the GitHub repository.
