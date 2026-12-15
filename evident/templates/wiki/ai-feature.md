<!-- wiki-feature: FEAT-<number> -->
# FEAT-<number> <feature name>

```yaml
id: FEAT-<number>
purpose: <one line>
actors: [<role>]
inputs:
  - name: <field>
    rule: <format and constraints>
outputs:
  success: <observable result>
  failure:
    - when: <condition>
      result: <error code/screen>
state_changes: <saves, deletes, external calls>
code:
  - <path>: <responsibility>
tests:
  - <path#test name>: <what it confirms>
constraints:
  - <rule> (source: <ADR/REQ/code>)
verification:
  status: <mock-verified | real-verified | unverified>
  last: <merge record or date>
change_impact:
  - <what is affected when this feature changes>
```
