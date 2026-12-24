---
title: "Coarse-Grained Simulation of Emulsion Stability"
---

# Coarse-Grained Simulation of Emulsion Stability

## Methods
Simulations were executed in Python 3.12 with PyTorch 2.4.1 and GROMACS 2024.2 using locked hyperparameters (cutoff 1.2 nm, timestep 2 fs). Five deterministic random seeds were run until energy convergence tolerance reached 1e-4.

## Benchmark Comparison
Model performance was benchmarked against a classical DLVO baseline and evaluated via feature ablation studies.

## Validation Boundary
Because this work is strictly in silico, results define simulation boundaries and require future wet-lab experimental validation before field deployment.
