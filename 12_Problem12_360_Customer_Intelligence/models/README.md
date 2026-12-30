# Models (pointer)

Problem 12 trains no new model: the unified score combines Problem 1's static PD, Problem 6's dynamic PD (`../../06_Problem6_Dynamic_Behavioral_Credit_Scoring/models/`), Problem 9's propensity model (`../../09_Problem9_Collections_Optimization/models/`) and Problem 10's actions with the weights in the frozen policy `../src/customer_intelligence_deployment_policy.json`. The per-customer profile (~29 MB) is not committed.
