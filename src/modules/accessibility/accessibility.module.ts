import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { AccessibilityController } from './accessibility.controller';
import { AccessibilityProfile } from './accessibility-profile.entity';
import { AccessibilityService } from './accessibility.service';
import { ConsentRecord } from './consent-record.entity';

@Module({
  imports: [TypeOrmModule.forFeature([AccessibilityProfile, ConsentRecord])],
  controllers: [AccessibilityController],
  providers: [AccessibilityService],
  exports: [AccessibilityService],
})
export class AccessibilityModule {}
