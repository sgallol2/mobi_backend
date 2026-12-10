import { Injectable } from '@nestjs/common';
import { GetActiveNetworkCatalogUseCase } from '../../../../network/application/use-cases/get-active-network-catalog.use-case';
import { NetworkCatalogPort } from '../../../application/ports/network-catalog.port';
import { NetworkSnapshot } from '../../../domain/value-objects/network-snapshot.vo';

/**
 * Adaptador del puerto hacia Gestion de la Red dentro del monolito: llama al caso de uso que
 * exporta NetworkModule. Si Red pasa a ser un servicio aparte, se reemplaza por un cliente remoto.
 */
@Injectable()
export class NetworkModuleCatalogAdapter implements NetworkCatalogPort {
  constructor(private readonly getActiveCatalog: GetActiveNetworkCatalogUseCase) {}

  current(): NetworkSnapshot | null {
    return this.getActiveCatalog.execute();
  }
}
