# Release checklist

- Review changes, third-party dependency license and attribution requirements,
  and security reports. The project is licensed under MIT.
- Run unit, lint, typecheck and integration checks separately, recording failures
  and environment limitations. Check CI on the exact release commit.
- Verify evidence-backed claims against `docs/EVIDENCE.md`; mark unrun live
  checks pending. Paid provider checks require an explicit decision and budget.
- Review the changelog and version, ensure secrets and generated runs are absent,
  and document any migration or compatibility considerations.
- Tag and publish only after owner review; retain links to relevant check outputs.
