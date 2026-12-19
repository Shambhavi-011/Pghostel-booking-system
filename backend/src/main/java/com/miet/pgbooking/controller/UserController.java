package com.miet.pgbooking.controller;

import java.util.Map;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.miet.pgbooking.dto.LoginDto;
import com.miet.pgbooking.entity.User;
import com.miet.pgbooking.service.UserService;

@RestController
@RequestMapping("/api/users")
@CrossOrigin(origins = "http://localhost:3000")
public class UserController {

    @Autowired
    private UserService userService;

    @PostMapping("/signup")
    @ResponseStatus(HttpStatus.CREATED)
    public Map<String, Object> registerUser(@RequestBody User user) {
        return publicProfile(userService.registerUser(user));
    }

    /** 200 with the user's public profile, or 401 "Invalid email or password." */
    @PostMapping("/login")
    public Map<String, Object> loginUser(@RequestBody LoginDto loginDto) {
        return publicProfile(userService.loginUser(loginDto.getEmail(), loginDto.getPassword()));
    }

    /** Never return the entity itself: it contains the password hash. */
    private static Map<String, Object> publicProfile(User user) {
        return Map.of(
                "id", user.getId(),
                "name", user.getName(),
                "email", user.getEmail(),
                "role", user.getRole());
    }
}
