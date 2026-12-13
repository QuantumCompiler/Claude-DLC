---
name: infrastructure-as-code
applies: Terraform, Kubernetes manifests, Helm charts, Dockerfiles, docker-compose, CloudFormation or Pulumi code
enabled: true
version: 1.0.0
author: QuantumCompiler
min-plugin: 0.2.0
---
# Infrastructure as code

Find infrastructure changes that would expose, break or quietly cost something once applied: an open port, a resource replaced instead of updated, a container that can't be rebuilt the same way twice.

## Investigate

- Read each changed resource whole, and the module or chart values it takes. Grep for where those values are set for each environment.
- Exposure: does the change open ingress to `0.0.0.0/0` or `::/0`, make a bucket or database public, add a public IP or load balancer, or widen an IAM policy (`*` actions or resources)?
- Replacement: in Terraform, does the change touch an attribute that forces a new resource (a name, a subnet, an engine version on some resources)? A database or volume that is destroyed and recreated loses its data. Look for `lifecycle { prevent_destroy }` on stateful resources.
- State and drift: is anything created by hand-coded ids, or moved without a `moved` block, so the plan would destroy and recreate it?
- Containers: is the base image pinned (a version or digest, not `latest`)? Does it run as root? Are secrets passed as build args or baked into layers? Is there a health check?
- Kubernetes: are CPU and memory requests and limits set? Liveness and readiness probes? `securityContext` (`runAsNonRoot`, `readOnlyRootFilesystem`)? Does a rollout keep enough replicas up?
- Environments: is a value changed for production that was meant for staging only, or the other way round?
- Cost: does it add something large or always-on (a big instance class, a NAT gateway per zone, unbounded autoscaling)?

## Levels

- **Critical**: applying it exposes data or systems to the internet, grants broad permissions, or destroys a stateful resource.
- **Medium**: a container or workload that can't be reproduced or kept healthy: unpinned images, missing limits or probes, running as root; a surprising cost.
- **Low**: missing tags, descriptions or `prevent_destroy` on something that would be painful to lose.

## Not a finding

- Style of HCL or YAML that a formatter or linter in the repository already enforces.
- Choices a comment or ADR in the change explains, unless the explanation is wrong.
- Application code: other review skills cover it.

## Example

```json
{
  "level": "critical",
  "title": "Database security group open to the whole internet",
  "file": "infra/rds.tf",
  "start_line": 22,
  "end_line": 27,
  "blurb": "The new ingress rule allows port 5432 from `0.0.0.0/0`. Applied, the production database answers anyone on the internet; only its password stands in the way.",
  "beyond_diff": "The other ingress rules in `infra/network.tf` allow only the app subnets' CIDRs.",
  "fix": "cidr_blocks = [for s in aws_subnet.app : s.cidr_block]",
  "fix_lang": "hcl",
  "confidence": "high"
}
```
