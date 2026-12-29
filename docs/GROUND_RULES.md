# Ground rules

These are built into the design. A fork that removes them is a different project.

## 1. Leads, not verdicts

The output of this system is a reason to look closer. It is never proof. Every packet says what the records show, what an innocent explanation would look like, and what is still unknown. Deciding whether something is fraud belongs to investigators and courts.

Never publish a packet as an accusation. Naming an organization as a fraudster without a finding by an authority can harm innocent people and expose you to a defamation claim.

## 2. Behavior and records only

Screens look at what an organization did and what the public record says: payments, filings, addresses, dates, volumes. They never use nationality, ethnicity, religion, or any similar trait of a person, and they never use names as a stand-in for those traits. A pack that does this will not be accepted.

## 3. Public data only

Use data you are allowed to have: published datasets, official registries, and records requests. Respect each source's terms and rate limits. Do not log in as someone else, bypass access controls, or scrape sites that prohibit it.

## 4. Organizations first

The subject of a screen is an organization or a registered provider acting in a public program. Private individuals who are not acting in that capacity are out of scope.

## 5. A human files, one packet at a time

This repo contains no code that submits anything anywhere, and it will not accept any. Before a packet leaves your machine, a person completes the review checklist at the end of that packet.

Agencies that accept tips from the public have limited staff. A flood of machine-made tips with thin evidence wastes their time and gives them a reason to stop reading tips from individuals at all. Send fewer, better leads.

## 6. A weekly cap you can honor

The wizard asks how many hours a week you can spend reading packets and sets a cap on how many packets the engine produces. If you cannot review it, the engine should not generate it.

## 7. Keep your findings private

Your database, packets, and notes contain names of real organizations that have not been found to have done anything wrong. Keep them off the internet. If you publish a fork, run `tools/leakcheck.py` first. See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

## The review checklist

Every packet ends with this list. All boxes are ticked by a person before anything is filed.

- [ ] I opened every source link and the numbers in the packet match the source.
- [ ] I read the innocent explanations and can say why each one does not account for the flags.
- [ ] At least two independent flags support this lead.
- [ ] The packet describes records and behavior only.
- [ ] The packet states facts and questions, not conclusions about guilt.
- [ ] I am filing with the one channel that handles this kind of matter, and I am not filing the same lead twice.
- [ ] I would be comfortable if the subject, an investigator, and a judge all read this exactly as written.
