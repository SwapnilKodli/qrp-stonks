"""Research experiments that consume QRP from outside it.

Code here imports ``qrp``; nothing in ``qrp`` imports it. An experiment may hold a
deliberately naive comparison arm that the platform makes inexpressible, which is
why it lives outside the package the import-linter contracts govern.
"""
