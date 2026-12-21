package com.homebase.security;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.core.userdetails.User;
import org.springframework.security.core.userdetails.UserDetailsService;
import org.springframework.security.core.userdetails.UsernameNotFoundException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class JwtAuthFilterTest {

    private final JwtUtil jwtUtil = mock(JwtUtil.class);
    private final UserDetailsService users = mock(UserDetailsService.class);
    private final JwtAuthFilter filter = new JwtAuthFilter(jwtUtil, users);

    @AfterEach
    void clearContext() {
        SecurityContextHolder.clearContext();
    }

    @Test
    void aValidTokenForAnExistingAccountSignsTheRequestIn() throws Exception {
        when(jwtUtil.isValid("good")).thenReturn(true);
        when(jwtUtil.extractEmail("good")).thenReturn("ana@example.com");
        when(users.loadUserByUsername("ana@example.com"))
                .thenReturn(User.withUsername("ana@example.com").password("x").roles("USER").build());
        MockFilterChain chain = new MockFilterChain();

        filter.doFilter(bearer("good"), new MockHttpServletResponse(), chain);

        assertThat(SecurityContextHolder.getContext().getAuthentication().getName()).isEqualTo("ana@example.com");
        assertThat(chain.getRequest()).isNotNull();
    }

    @Test
    void aValidTokenForAnAccountThatNoLongerExistsContinuesSignedOut() throws Exception {
        when(jwtUtil.isValid("orphan")).thenReturn(true);
        when(jwtUtil.extractEmail("orphan")).thenReturn("gone@example.com");
        when(users.loadUserByUsername("gone@example.com")).thenThrow(new UsernameNotFoundException("gone"));
        MockFilterChain chain = new MockFilterChain();

        filter.doFilter(bearer("orphan"), new MockHttpServletResponse(), chain);

        assertThat(SecurityContextHolder.getContext().getAuthentication()).isNull();
        assertThat(chain.getRequest()).as("the request still reaches the rest of the chain").isNotNull();
    }

    @Test
    void anInvalidTokenNeverLooksUpAnAccount() throws Exception {
        when(jwtUtil.isValid("forged")).thenReturn(false);
        MockFilterChain chain = new MockFilterChain();

        filter.doFilter(bearer("forged"), new MockHttpServletResponse(), chain);

        verify(users, never()).loadUserByUsername(anyString());
        assertThat(SecurityContextHolder.getContext().getAuthentication()).isNull();
        assertThat(chain.getRequest()).isNotNull();
    }

    private static MockHttpServletRequest bearer(String token) {
        MockHttpServletRequest request = new MockHttpServletRequest("GET", "/api/saved-listings");
        request.addHeader("Authorization", "Bearer " + token);
        return request;
    }
}
