package com.miet.pgbooking.controller;

import java.util.Map;

import org.springframework.beans.factory.annotation.Value;

import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestTemplate;

@RestController
@RequestMapping("/api/ai")
@CrossOrigin(origins = "http://localhost:3000")

public class AiController {

    private final RestTemplate restTemplate = new RestTemplate();

    @Value("${ai.service.url:http://localhost:8001}")
    private String aiServiceUrl;

    // 1. rent Prediction API
    @PostMapping("/suggest-rent")
    public Map<String, Object> getrentSuggestion(@RequestBody Map<String, Object> pgDetails) {
        String pythonApiUrl = aiServiceUrl + "/predict-rent";
        try {
            return restTemplate.postForObject(pythonApiUrl, pgDetails, Map.class);
        } catch (Exception e) {
            return Map.of("error", "AI rent Server se connection fail ho gaya.");
        }
    }

    // 2. Fake Listing Detection API
    @PostMapping("/check-fake")
    public Map<String, Object> checkFakeListing(@RequestBody Map<String, Object> fakeDetails) {
        String pythonApiUrl = aiServiceUrl + "/check-fake";
        try {
            return restTemplate.postForObject(pythonApiUrl, fakeDetails, Map.class);
        } catch (Exception e) {
            return Map.of("error", "AI Fake Detector service band hai.");
        }
    }

    // 3. PG Recommendation API (Naya Added)
    @PostMapping("/recommend")
    public Map<String, Object> getRecommendations(@RequestBody Map<String, Object> preferences) {
        String pythonApiUrl = aiServiceUrl + "/recommend-pg";
        try {
            return restTemplate.postForObject(pythonApiUrl, preferences, Map.class);
        } catch (Exception e) {
            return Map.of("error", "AI Recommender service connect nahi ho payi.");
        }
    }
}