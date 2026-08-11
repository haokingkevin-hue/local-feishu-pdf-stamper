# Security policy

Do not open a public issue containing an App Secret, company seal, customer PDF, audit log, or employee `open_id`.

If a credential is exposed, rotate it immediately in the Feishu developer console and remove it from every local configuration and Git history. Use GitHub private vulnerability reporting for security defects when it is enabled for the repository.

This project applies PNG image overlays to PDFs. It does not create a certificate-authority digital signature. Deploy it only for documents and seals you are authorized to use, with sender allowlists and restricted filesystem permissions.
