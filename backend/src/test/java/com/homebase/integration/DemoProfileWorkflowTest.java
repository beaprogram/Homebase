package com.homebase.integration;

import org.springframework.test.context.ActiveProfiles;

/** The configuration the public demo runs: no database service at all. */
@ActiveProfiles("demo")
class DemoProfileWorkflowTest extends ListingWorkflow {
}
