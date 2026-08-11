"""procThumper workers sub-package.

Contains worker functions/classes that run CPU stress (multiprocessing),
GPU stress (thread), AI inference stress (thread), and telemetry polling
(thread).  All worker → UI communication is one-way queue push only.
"""
