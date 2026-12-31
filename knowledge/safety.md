# CATIA automation safety

Never mutate, save, or close a protected document. Modification requests require a unique request identifier and an expected document state version. A timeout means outcome unknown; inspect request status before any retry.
