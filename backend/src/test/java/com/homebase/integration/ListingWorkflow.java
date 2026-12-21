package com.homebase.integration;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.homebase.security.JwtUtil;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import java.util.Map;
import java.util.UUID;

import static org.hamcrest.Matchers.everyItem;
import static org.hamcrest.Matchers.greaterThanOrEqualTo;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.is;
import static org.hamcrest.Matchers.lessThanOrEqualTo;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * The workflow a visitor follows, through the real security chain, services, repositories and Flyway
 * migrations. Each subclass runs it on one of the databases the application supports, so the demo
 * cannot drift from the PostgreSQL deployment unnoticed.
 */
@SpringBootTest
@AutoConfigureMockMvc
abstract class ListingWorkflow {

    private static final int SEEDED_LISTINGS = 20;

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @Autowired JwtUtil jwtUtil;

    @Test
    void seededListingsAreReturned() throws Exception {
        mvc.perform(get("/api/listings").param("size", "18"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.content", hasSize(18)))
                .andExpect(jsonPath("$.totalElements", is(SEEDED_LISTINGS)))
                .andExpect(jsonPath("$.totalPages", is(2)));
    }

    @Test
    void filtersCombine() throws Exception {
        mvc.perform(get("/api/listings")
                        .param("type", "RENTAL").param("maxPrice", "3200").param("minBedrooms", "2"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements", greaterThanOrEqualTo(1)))
                .andExpect(jsonPath("$.content[*].type", everyItem(is("RENTAL"))))
                .andExpect(jsonPath("$.content[*].price", everyItem(lessThanOrEqualTo(3200.0))))
                .andExpect(jsonPath("$.content[*].bedrooms", everyItem(greaterThanOrEqualTo(2))));
    }

    @Test
    void pageSizeIsCapped() throws Exception {
        mvc.perform(get("/api/listings").param("size", "1000000"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.size", is(100)));
    }

    @Test
    void unknownListingIsNotFound() throws Exception {
        mvc.perform(get("/api/listings/999999")).andExpect(status().isNotFound());
    }

    @Test
    void visitorRegistersSavesAndRemovesAListing() throws Exception {
        String token = register();
        long listing = json.readTree(mvc.perform(get("/api/listings").param("size", "1"))
                .andReturn().getResponse().getContentAsString()).at("/content/0/id").asLong();

        mvc.perform(post("/api/saved-listings/{id}", listing).header("Authorization", "Bearer " + token))
                .andExpect(status().isCreated());
        mvc.perform(get("/api/saved-listings").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(1)))
                .andExpect(jsonPath("$[0].listing.id", is((int) listing)));

        // Saved listings belong to one account.
        mvc.perform(get("/api/saved-listings").header("Authorization", "Bearer " + register()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(0)));

        mvc.perform(delete("/api/saved-listings/{id}", listing).header("Authorization", "Bearer " + token))
                .andExpect(status().isNoContent());
        mvc.perform(get("/api/saved-listings").header("Authorization", "Bearer " + token))
                .andExpect(jsonPath("$", hasSize(0)));
    }

    @Test
    void savedListingsNeedAnAccount() throws Exception {
        mvc.perform(get("/api/saved-listings")).andExpect(status().is4xxClientError());
    }

    @Test
    void aTokenForAnAccountThatNoLongerExistsIsTreatedAsSignedOut() throws Exception {
        // What a browser still holds after the in-memory demo database restarts empty.
        String orphan = jwtUtil.generateToken("deleted-" + UUID.randomUUID() + "@example.com");

        mvc.perform(get("/api/listings").header("Authorization", "Bearer " + orphan))
                .andExpect(status().isOk());
        mvc.perform(get("/api/saved-listings").header("Authorization", "Bearer " + orphan))
                .andExpect(status().is4xxClientError());
    }

    private String register() throws Exception {
        String body = json.writeValueAsString(Map.of(
                "name", "Test Visitor",
                "email", "visitor-" + UUID.randomUUID() + "@example.com",
                "password", "a-long-test-password"));
        JsonNode response = json.readTree(mvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString());
        return response.get("token").asText();
    }
}
