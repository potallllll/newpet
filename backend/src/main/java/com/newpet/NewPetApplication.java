package com.newpet;

import com.newpet.auth.SyntheticAuthGuard;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class NewPetApplication {
    public static void main(String[] args) {
        var application = new SpringApplication(NewPetApplication.class);
        application.addInitializers(new SyntheticAuthGuard());
        application.run(args);
    }
}
