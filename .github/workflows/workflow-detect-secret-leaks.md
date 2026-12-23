# Workflow Detect Secrets Leaks

- **Purpose:** Automate the detection of secret leaks in the code repository
by integrating tools like `Trufflehog`. This workflow scans
the repository for sensitive information and ensures compliance with security
best practices.

- **Usage:** This workflow is triggered on push events to any branch and can
also be called by other workflows using `workflow_call`. It runs secret
scanning tools to identify and report potential leaks.

## Workflow Details

1. **Scanning and Reporting:**
   - The `Trufflehog` tool performs a comprehensive scan to identify both
   verified and unknown secrets, providing detailed results. The Trufflehog
   configuration is checked out from a pinned commit of this repository, using
   the custom rules in `trufflehog_config.yaml`. Update the pinned commit when
   changes to the configuration should be picked up.
