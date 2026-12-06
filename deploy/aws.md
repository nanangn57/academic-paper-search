# AWS processing VM

Account: `205542837194` (`Assembly Required`), region `ap-southeast-2`.
Free plan. Download, Spark jobs, embeddings, and subtopics run on this temporary VM, then the instance is stopped.

## Current instance

| Item | Value |
|---|---|
| Name | `arxivlens` |
| Instance ID | `i-0ecc806150ff93f28` |
| Type | `m7i-flex.large` (2 vCPU, 7.6 GiB) |
| AMI | Ubuntu 26.04.1 LTS |
| Disk | 100 GiB |
| Key pair | `arxivlens` |
| Security group | `launch-wizard-1` (`sg-064ba6a3b81a7e5a4`) |
| SSH | TCP 22 from `171.250.163.87/32` |
| AZ | `ap-southeast-2b` |
| Public IP after 6 Dec 2026 restart | `54.66.39.248` |
| Public DNS | `ec2-54-66-39-248.ap-southeast-2.compute.amazonaws.com` |

The public IP changes after Stop then Start. Copy the new Public IPv4 address from the EC2 console before SSH.

## SSH

```bash
ssh -i ~/Downloads/arxivlens.pem -o IdentitiesOnly=yes ubuntu@54.66.39.248
```

## Stop after the embedding job

Console: select `arxivlens` → **Instance state → Stop instance**.

Stopped instances do not incur compute charges. The 100 GiB EBS volume still uses a small amount of credit while it exists.

Step 3 uses this VM for the raw snapshot download and Spark profile. Later pipeline jobs stay on the VM until the Parquet files are copied back.

## Embedding timing

Timed on `arxivlens` with `all-MiniLM-L6-v2`, CPU, batch size 64:

- 20,000 cleaned papers in **1,099.57 s**
- **18.189 papers/s**
- dimension **384**

Full cleaned set: 3,224,542 papers.

- Estimated runtime: 3,224,542 / 18.189 ≈ **49.2 hours**
- Estimated `m7i-flex.large` compute: 49.2 × $0.12 ≈ **$5.90**, inside the $100 credit with the $50 buffer

Batch size 128 was slower on this VM (**15.701 papers/s**), so the full job uses batch size 64.

The CPU job was stopped after **211,520** papers. Those vectors are saved on the VM at:

- `/home/ubuntu/academic-paper-search/data/processed/embed-checkpoints/embeddings.partial.recovered.parquet`
- `/home/ubuntu/academic-paper-search/data/processed/embeddings.partial.recovered.parquet`

The Free plan rejected a change to `g4dn.xlarge` with `FreeTierRestrictionError`. Remaining embeddings continue on the Mac M1 Pro GPU.

Mac GPU timing, `all-MiniLM-L6-v2`, MPS, batch size 64:

- encode-only sample, 2,048 papers: **486.65 papers/s**
- resume smoke, 5,120 papers including parquet writes: **369.14 papers/s**
- remaining papers: 3,224,542 − 211,520 = **3,013,022**
- estimate: 3,013,022 / 369 to 487 papers/s ≈ **1.7 to 2.3 hours**

Copied Parquet on the Mac lives in `/Users/MAC/arxivlens-data/processed` because the OneDrive project folder timed out on large writes. Docker mounts that directory for the local demo.
