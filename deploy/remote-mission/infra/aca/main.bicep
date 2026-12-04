// Missions à distance sur Azure Container Apps : infrastructure d'un groupe de ressources, reproductible.
//
//   az deployment group create -g <groupe> -f main.bicep -p @main.parameters.json deployApps=false   # 1er passage
//   (pousser les images dans le registre créé, sortie registryServer)
//   az deployment group create -g <groupe> -f main.bicep -p @main.parameters.json                    # ensuite
//
// Deux réseaux appairés :
//   - vnet-sessions : environnement Container Apps du hub et des sessions (sous-réseau délégué, NSG en liste
//     blanche : GitLab, modèles, relais de sortie, Azure ; Internet refusé), politique de sécurité DNS (seuls les
//     domaines permis se résolvent, le reste est bloqué : pas de fuite par requête DNS) ;
//   - vnet-relais : environnement interne du relais de sortie (egress_proxy.py, ingress TCP sur une adresse fixe),
//     seul à sortir sur Internet en 443 et à résoudre tous les noms (il applique la liste de chaque mission).
// Registre sans compte admin ni tirage anonyme, identité de tirage (AcrPull) ; stockage Azure Files des sessions
// (clé partagée exigée par les montages de Container Apps, réseau limité au sous-réseau des sessions) ; identité du
// hub avec un rôle personnalisé limité à ce que le hub appelle (apps, stockages de l'environnement, partages, clés
// du compte, étiquettes, attribution de l'identité de tirage), au lieu de Contributeur.
// Le hub et le relais reçoivent hub.json en secret monté (/etc/myskills/hub.json) : la configuration donnée en
// paramètre (hubConfig), complétée par ce que l'infrastructure connaît (environnement, stockage, identités,
// registre, adresse du relais).

targetScope = 'resourceGroup'

@description('Préfixe des noms de ressources (minuscules et chiffres).')
@minLength(3)
@maxLength(12)
param prefix string = 'myskills'

param location string = resourceGroup().location

@description('Plage du réseau des sessions et du hub.')
param sessionsVnetCidr string = '10.40.0.0/22'
@description('Sous-réseau de l\'environnement des sessions (/23 au moins conseillé : une adresse par réplica).')
param sessionsSubnetCidr string = '10.40.0.0/23'
@description('Sous-réseau des liens privés (registre, stockage) : ni Internet ni service Azure partagé pour les sessions.')
param privateLinkSubnetCidr string = '10.40.2.0/27'
@description('Adresses (CIDR) autorisées à pousser dans le registre : poste ou CI qui construit les images.')
param registryAllowedIps array = []
@description('Plage du réseau du relais de sortie.')
param relayVnetCidr string = '10.41.0.0/24'
@description('Sous-réseau de l\'environnement du relais (/27 au moins).')
param relaySubnetCidr string = '10.41.0.0/27'

@description('Plages de GitLab joignables en direct par le hub et les sessions (Private Link ou adresses fixes), port 443.')
@minLength(1)
param gitlabCidrs array
@description('Plages des modèles joignables en direct (Private Link de LiteLLM ou de Foundry), port 443. Vide : modèles par le relais.')
param llmCidrs array = []
@description('Domaines résolus par le DNS des sessions et du hub (GitLab, LiteLLM ou Foundry...), sous-domaines compris. Ceux d\'Azure (platformDomains) s\'y ajoutent.')
param allowedDomains array
@description('Domaines d\'Azure nécessaires à Container Apps (plateforme, images de Microsoft, identité, ARM). Zones tenues par Microsoft : une requête n\'y atteint pas de serveur tiers. Registre et stockage s\'ajoutent par leur nom exact.')
param platformDomains array = [
  'azmk8s.io'
  'azurecontainerapps.io'
  'azurecontainerapps.dev'
  'mcr.microsoft.com'
  'data.mcr.microsoft.com'
  'microsoftonline.com'
  'identity.azure.net'
  split(environment().resourceManager, '/')[2] // management.azure.com
]
@description('Block (défaut) : tout nom hors liste est refusé. Alert : seulement journalisé, pour diagnostiquer un premier déploiement ; à remettre à Block ensuite.')
@allowed(['Block', 'Alert'])
param dnsDefaultAction string = 'Block'

@description('false au premier passage : réseau, registre, stockage et identités seulement, le temps de pousser les images ; true ensuite (hub et relais).')
param deployApps bool = true

@description('Image du hub (Dockerfile.service), aussi celle du relais de sortie.')
param hubImage string = ''
@description('Configuration du hub (hub.json) sans ce que fournit l\'infrastructure : hub.backend (kind aca, image, gate_image...), missions, discovery, egress (catalog...).')
param hubConfig object
@description('Secrets du hub, variable -> valeur : HUB_SECRET, HUB_GITLAB_SECRET, GITLAB_ACCESS_TOKEN et ceux nommés par session_secrets.')
@secure()
param hubSecrets object
@description('Clé des jetons de sortie (EGRESS_SECRET), 32 caractères au moins, distincte de HUB_SECRET. Vide : pas de relais de sortie.')
@secure()
param egressSecret string = ''
@description('Port du relais de sortie.')
param relayPort int = 3128

var egress = !empty(egressSecret)
var names = {
  logs: '${prefix}-logs'
  registry: take('${replace(prefix, '-', '')}${uniqueString(resourceGroup().id)}', 50)
  storage: take('${replace(prefix, '-', '')}${uniqueString(resourceGroup().id, 'files')}', 24)
  sessionsEnv: '${prefix}-sessions'
  relayEnv: '${prefix}-relais'
}
var privateNames = [
  '${names.registry}.azurecr.io'
  '${names.registry}.${location}.data.azurecr.io'
  'privatelink.azurecr.io'
  '${names.storage}.file.${environment().suffixes.storage}'
  'privatelink.file.${environment().suffixes.storage}'
]
var appSecrets = [for item in items(hubSecrets): {
  name: toLower(replace(item.key, '_', '-'))
  value: item.value
}]
var appSecretEnv = [for item in items(hubSecrets): {
  name: item.key
  secretRef: toLower(replace(item.key, '_', '-'))
}]

// -- journaux ------------------------------------------------------------------------------------------
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: names.logs
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// -- réseau des sessions -------------------------------------------------------------------------------
// Ni Storage, ni AzureContainerRegistry, ni AzureMonitor : registre et stockage par liens privés, journaux par la
// plateforme (diagnostics) ; sinon une session pourrait écrire dans un compte ou un registre d'un tiers. Restent ARM et
// Entra ID (identité du hub, tirage des images) : voir « Limites » du README.
var platformRules = [
  { name: 'mcr', tag: 'MicrosoftContainerRegistry', ports: ['443'] }
  { name: 'frontdoor-mcr', tag: 'AzureFrontDoor.FirstParty', ports: ['443'] }
  { name: 'entra-id', tag: 'AzureActiveDirectory', ports: ['443'] }
  { name: 'arm', tag: 'AzureResourceManager', ports: ['443'] }
]

var platformNsgRules = [for (rule, i) in platformRules: {
  name: 'sortie-${rule.name}'
  properties: {
    priority: 200 + i * 10
    direction: 'Outbound'
    access: 'Allow'
    protocol: 'Tcp'
    sourceAddressPrefix: sessionsSubnetCidr
    sourcePortRange: '*'
    destinationAddressPrefix: rule.tag
    destinationPortRanges: rule.ports
  }
}]

resource sessionsNsg 'Microsoft.Network/networkSecurityGroups@2024-05-01' = {
  name: '${prefix}-sessions-nsg'
  location: location
  properties: {
    securityRules: concat(
      [
        {
          name: 'entree-hub-https'
          properties: {
            priority: 100
            direction: 'Inbound'
            access: 'Allow'
            protocol: 'Tcp'
            sourceAddressPrefix: 'Internet'
            sourcePortRange: '*'
            destinationAddressPrefix: sessionsSubnetCidr
            destinationPortRanges: ['80', '443']
          }
        }
        {
          name: 'sortie-sous-reseau'
          properties: {
            priority: 100
            direction: 'Outbound'
            access: 'Allow'
            protocol: '*'
            sourceAddressPrefix: sessionsSubnetCidr
            sourcePortRange: '*'
            destinationAddressPrefix: sessionsSubnetCidr
            destinationPortRange: '*'
          }
        }
        {
          name: 'sortie-liens-prives'
          properties: {
            priority: 105
            direction: 'Outbound'
            access: 'Allow'
            protocol: 'Tcp'
            sourceAddressPrefix: sessionsSubnetCidr
            sourcePortRange: '*'
            destinationAddressPrefix: privateLinkSubnetCidr
            destinationPortRanges: ['443', '445']
          }
        }
        {
          name: 'sortie-relais'
          properties: {
            priority: 110
            direction: 'Outbound'
            access: 'Allow'
            protocol: 'Tcp'
            sourceAddressPrefix: sessionsSubnetCidr
            sourcePortRange: '*'
            destinationAddressPrefix: relaySubnetCidr
            destinationPortRange: string(relayPort)
          }
        }
      ],
      [
        {
          name: 'sortie-gitlab'
          properties: {
            priority: 120
            direction: 'Outbound'
            access: 'Allow'
            protocol: 'Tcp'
            sourceAddressPrefix: sessionsSubnetCidr
            sourcePortRange: '*'
            destinationAddressPrefixes: gitlabCidrs
            destinationPortRange: '443'
          }
        }
      ],
      empty(llmCidrs) ? [] : [
        {
          name: 'sortie-modeles'
          properties: {
            priority: 130
            direction: 'Outbound'
            access: 'Allow'
            protocol: 'Tcp'
            sourceAddressPrefix: sessionsSubnetCidr
            sourcePortRange: '*'
            destinationAddressPrefixes: llmCidrs
            destinationPortRange: '443'
          }
        }
      ],
      platformNsgRules,
      [
        {
          name: 'refus-reseau-interne'
          properties: {
            priority: 4000
            direction: 'Outbound'
            access: 'Deny'
            protocol: '*'
            sourceAddressPrefix: '*'
            sourcePortRange: '*'
            destinationAddressPrefix: 'VirtualNetwork'
            destinationPortRange: '*'
          }
        }
        {
          name: 'refus-internet'
          properties: {
            priority: 4010
            direction: 'Outbound'
            access: 'Deny'
            protocol: '*'
            sourceAddressPrefix: '*'
            sourcePortRange: '*'
            destinationAddressPrefix: 'Internet'
            destinationPortRange: '*'
          }
        }
      ]
    )
  }
}

resource sessionsVnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${prefix}-sessions-vnet'
  location: location
  properties: {
    addressSpace: { addressPrefixes: [sessionsVnetCidr] }
    subnets: [
      {
        name: 'sessions'
        properties: {
          addressPrefix: sessionsSubnetCidr
          networkSecurityGroup: { id: sessionsNsg.id }
          delegations: [{ name: 'aca', properties: { serviceName: 'Microsoft.App/environments' } }]
        }
      }
      {
        name: 'liens-prives'
        properties: {
          addressPrefix: privateLinkSubnetCidr
          privateEndpointNetworkPolicies: 'Enabled'
        }
      }
    ]
  }
}

// -- réseau du relais de sortie ------------------------------------------------------------------------
resource relayNsg 'Microsoft.Network/networkSecurityGroups@2024-05-01' = if (egress) {
  name: '${prefix}-relais-nsg'
  location: location
  properties: {
    securityRules: [
      {
        name: 'entree-sessions'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: sessionsSubnetCidr
          sourcePortRange: '*'
          destinationAddressPrefix: relaySubnetCidr
          destinationPortRange: string(relayPort)
        }
      }
      {
        name: 'refus-entree-reseau'
        properties: {
          priority: 4000
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourceAddressPrefix: 'Internet'
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '*'
        }
      }
      {
        name: 'sortie-sous-reseau'
        properties: {
          priority: 100
          direction: 'Outbound'
          access: 'Allow'
          protocol: '*'
          sourceAddressPrefix: relaySubnetCidr
          sourcePortRange: '*'
          destinationAddressPrefix: relaySubnetCidr
          destinationPortRange: '*'
        }
      }
      {
        name: 'sortie-registre-prive'
        properties: {
          priority: 150
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: relaySubnetCidr
          sourcePortRange: '*'
          destinationAddressPrefix: privateLinkSubnetCidr
          destinationPortRange: '443'
        }
      }
      {
        name: 'refus-reseau-interne'
        properties: {
          priority: 200
          direction: 'Outbound'
          access: 'Deny'
          protocol: '*'
          sourceAddressPrefix: '*'
          sourcePortRange: '*'
          destinationAddressPrefix: sessionsVnetCidr
          destinationPortRange: '*'
        }
      }
      {
        name: 'sortie-internet-https'
        properties: {
          priority: 300
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourceAddressPrefix: relaySubnetCidr
          sourcePortRange: '*'
          destinationAddressPrefix: 'Internet'
          destinationPortRange: '443'
        }
      }
      {
        name: 'refus-internet'
        properties: {
          priority: 4000
          direction: 'Outbound'
          access: 'Deny'
          protocol: '*'
          sourceAddressPrefix: '*'
          sourcePortRange: '*'
          destinationAddressPrefix: 'Internet'
          destinationPortRange: '*'
        }
      }
    ]
  }
}

resource relayVnet 'Microsoft.Network/virtualNetworks@2024-05-01' = if (egress) {
  name: '${prefix}-relais-vnet'
  location: location
  properties: {
    addressSpace: { addressPrefixes: [relayVnetCidr] }
    subnets: [
      {
        name: 'relais'
        properties: {
          addressPrefix: relaySubnetCidr
          networkSecurityGroup: { id: relayNsg.id }
          delegations: [{ name: 'aca', properties: { serviceName: 'Microsoft.App/environments' } }]
        }
      }
    ]
  }
}

resource sessionsToRelay 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = if (egress) {
  parent: sessionsVnet
  name: 'vers-relais'
  properties: {
    remoteVirtualNetwork: { id: relayVnet.id }
    allowVirtualNetworkAccess: true
    allowForwardedTraffic: false
  }
}

resource relayToSessions 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = if (egress) {
  parent: relayVnet
  name: 'vers-sessions'
  properties: {
    remoteVirtualNetwork: { id: sessionsVnet.id }
    allowVirtualNetworkAccess: true
    allowForwardedTraffic: false
  }
}

// -- DNS des sessions : liste blanche, le reste bloqué -------------------------------------------------
resource dnsPolicy 'Microsoft.Network/dnsResolverPolicies@2025-05-01' = {
  name: '${prefix}-dns'
  location: location
}

resource dnsAllowed 'Microsoft.Network/dnsResolverDomainLists@2025-05-01' = {
  name: '${prefix}-dns-permis'
  location: location
  properties: {
    domains: [for domain in union(allowedDomains, platformDomains, privateNames): endsWith(domain, '.') ? domain : '${domain}.']
  }
}

resource dnsEverything 'Microsoft.Network/dnsResolverDomainLists@2025-05-01' = {
  name: '${prefix}-dns-tout'
  location: location
  properties: {
    domains: ['.']
  }
}

resource dnsAllowRule 'Microsoft.Network/dnsResolverPolicies/dnsSecurityRules@2025-05-01' = {
  parent: dnsPolicy
  name: 'permis'
  location: location
  properties: {
    priority: 100
    action: { actionType: 'Allow' }
    dnsResolverDomainLists: [{ id: dnsAllowed.id }]
    dnsSecurityRuleState: 'Enabled'
  }
}

resource dnsBlockRule 'Microsoft.Network/dnsResolverPolicies/dnsSecurityRules@2025-05-01' = {
  parent: dnsPolicy
  name: 'reste'
  location: location
  properties: {
    priority: 65000
    action: { actionType: dnsDefaultAction }
    dnsResolverDomainLists: [{ id: dnsEverything.id }]
    dnsSecurityRuleState: 'Enabled'
  }
}

resource dnsLink 'Microsoft.Network/dnsResolverPolicies/virtualNetworkLinks@2025-05-01' = {
  parent: dnsPolicy
  name: 'sessions'
  location: location
  properties: {
    virtualNetwork: { id: sessionsVnet.id }
  }
  dependsOn: [dnsAllowRule, dnsBlockRule]
}

resource dnsLogs 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: dnsPolicy
  name: 'journaux'
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
  }
}

// -- registre, stockage, identités ---------------------------------------------------------------------
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: names.registry
  location: location
  sku: { name: 'Premium' } // lien privé et filtre d'adresses
  properties: {
    adminUserEnabled: false // tirage par l'identité seulement ; tirage anonyme désactivé par défaut
    publicNetworkAccess: empty(registryAllowedIps) ? 'Disabled' : 'Enabled'
    networkRuleSet: {
      defaultAction: 'Deny'
      ipRules: [for ip in registryAllowedIps: { action: 'Allow', value: ip }]
    }
    networkRuleBypassOptions: 'None'
  }
}

resource pullIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-tirage'
  location: location
}

var acrPull = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
resource pullRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: registry
  name: guid(registry.id, pullIdentity.id, acrPull)
  properties: {
    roleDefinitionId: acrPull
    principalId: pullIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: names.storage
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: true // montages Azure Files de Container Apps (clé du compte, lue par le hub)
    publicNetworkAccess: 'Disabled' // partages par lien privé ; le hub les crée par ARM (plan de contrôle)
    networkAcls: { defaultAction: 'Deny', bypass: 'None' }
  }
}

var privateLinks = [
  { name: 'registre', id: registry.id, group: 'registry', zone: 'privatelink.azurecr.io' }
  { name: 'fichiers', id: storage.id, group: 'file', zone: 'privatelink.file.${environment().suffixes.storage}' }
]

resource privateZones 'Microsoft.Network/privateDnsZones@2024-06-01' = [for link in privateLinks: {
  name: link.zone
  location: 'global'
}]

resource privateZoneLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (link, i) in privateLinks: {
  parent: privateZones[i]
  name: 'sessions'
  location: 'global'
  properties: {
    virtualNetwork: { id: sessionsVnet.id }
    registrationEnabled: false
  }
}]

resource registryZoneRelay 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = if (egress) {
  parent: privateZones[0] // le relais tire son image du registre par le lien privé, à travers l'appairage
  name: 'relais'
  location: 'global'
  properties: {
    virtualNetwork: { id: relayVnet.id }
    registrationEnabled: false
  }
}

resource privateEndpoints 'Microsoft.Network/privateEndpoints@2024-05-01' = [for link in privateLinks: {
  name: '${prefix}-${link.name}-pe'
  location: location
  properties: {
    subnet: { id: sessionsVnet.properties.subnets[1].id }
    privateLinkServiceConnections: [{ name: link.name, properties: { privateLinkServiceId: link.id, groupIds: [link.group] } }]
  }
}]

resource privateZoneGroups 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = [for (link, i) in privateLinks: {
  parent: privateEndpoints[i]
  name: 'defaut'
  properties: {
    privateDnsZoneConfigs: [{ name: link.name, properties: { privateDnsZoneId: privateZones[i].id } }]
  }
}]

resource hubIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-hub'
  location: location
}

resource hubRoleDefinition 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, 'myskills-hub-sessions')
  properties: {
    roleName: 'Hub des missions à distance (${resourceGroup().name})'
    description: 'Sessions du hub myskills : apps Container Apps, stockages de l\'environnement, partages Azure Files, clés du compte, étiquettes, attribution de l\'identité de tirage. Rien d\'autre.'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [
      {
        actions: [
          'Microsoft.App/containerApps/*'
          'Microsoft.App/managedEnvironments/read'
          'Microsoft.App/managedEnvironments/join/action'
          'Microsoft.App/managedEnvironments/storages/*'
          'Microsoft.Storage/storageAccounts/read'
          'Microsoft.Storage/storageAccounts/listKeys/action'
          'Microsoft.Storage/storageAccounts/fileServices/shares/*'
          'Microsoft.Resources/tags/*'
          'Microsoft.ManagedIdentity/userAssignedIdentities/assign/action'
        ]
        notActions: []
      }
    ]
  }
}

resource hubRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, hubIdentity.id, hubRoleDefinition.id)
  properties: {
    roleDefinitionId: hubRoleDefinition.id
    principalId: hubIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// -- environnements ------------------------------------------------------------------------------------
resource sessionsEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: names.sessionsEnv
  location: location
  properties: {
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
    vnetConfiguration: {
      infrastructureSubnetId: sessionsVnet.properties.subnets[0].id
      internal: false // le hub a un ingress public ; les sessions restent internes (créées par le hub)
    }
    appLogsConfiguration: { destination: 'azure-monitor' } // envoyés par la plateforme (diagnostics ci-dessous)
  }
  dependsOn: [dnsLink, privateZoneGroups, privateZoneLinks]
}

resource sessionsEnvLogs 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: sessionsEnv
  name: 'journaux'
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
  }
}

resource relayEnv 'Microsoft.App/managedEnvironments@2024-03-01' = if (egress) {
  name: names.relayEnv
  location: location
  properties: {
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
    vnetConfiguration: {
      infrastructureSubnetId: relayVnet!.properties.subnets[0].id
      internal: true
    }
    appLogsConfiguration: { destination: 'azure-monitor' } // envoyés par la plateforme (diagnostics ci-dessous)
  }
}

resource relayEnvLogs 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = if (egress) {
  scope: relayEnv
  name: 'journaux'
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
  }
}

// -- hub.json complété par l'infrastructure ------------------------------------------------------------
var relayAddress = egress ? 'http://${relayEnv!.properties.staticIp}:${relayPort}' : ''
var backend = union(hubConfig.hub.backend, {
  kind: 'aca'
  subscription: subscription().subscriptionId
  resource_group: resourceGroup().name
  environment: sessionsEnv.name
  storage_account: storage.name
  identity_client_id: hubIdentity.properties.clientId
  registry: { server: registry.properties.loginServer, identity: pullIdentity.id }
})
var finalConfig = union(hubConfig, { hub: union(hubConfig.hub, { backend: backend }) },
  egress ? { egress: union(hubConfig.?egress ?? {}, { proxy: relayAddress }) } : {})
var configSecret = [{ name: 'hub-json', value: string(finalConfig) }]
var egressSecrets = egress ? [{ name: 'egress-secret', value: egressSecret }] : []
var egressEnv = egress ? [{ name: 'EGRESS_SECRET', secretRef: 'egress-secret' }] : []
var configVolume = {
  name: 'configuration'
  storageType: 'Secret'
  secrets: [{ secretRef: 'hub-json', path: 'hub.json' }]
}

// -- relais de sortie ----------------------------------------------------------------------------------
resource relayApp 'Microsoft.App/containerApps@2024-03-01' = if (egress && deployApps) {
  name: '${prefix}-relais'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${pullIdentity.id}': {} } }
  properties: {
    environmentId: relayEnv.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      secrets: concat(configSecret, egressSecrets)
      registries: [{ server: registry.properties.loginServer, identity: pullIdentity.id }]
      ingress: {
        external: true // dans le réseau : l'environnement est interne
        transport: 'tcp'
        targetPort: relayPort
        exposedPort: relayPort
      }
    }
    template: {
      containers: [
        {
          name: 'relais'
          image: hubImage
          command: ['python', '/opt/myskills/deploy/remote-mission/service/scripts/egress_proxy.py', 'serve', '--config', '/etc/myskills/hub.json', '--host', '0.0.0.0', '--port', string(relayPort)]
          env: egressEnv
          resources: { cpu: json('0.5'), memory: '1Gi' }
          volumeMounts: [{ volumeName: 'configuration', mountPath: '/etc/myskills' }]
        }
      ]
      volumes: [configVolume]
      scale: { minReplicas: 1, maxReplicas: 2 }
    }
  }
  dependsOn: [pullRole, registryZoneRelay, privateZoneGroups]
}

// -- hub -----------------------------------------------------------------------------------------------
resource hubApp 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: '${prefix}-hub'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${hubIdentity.id}': {}, '${pullIdentity.id}': {} }
  }
  properties: {
    environmentId: sessionsEnv.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      secrets: concat(configSecret, appSecrets, egressSecrets)
      registries: [{ server: registry.properties.loginServer, identity: pullIdentity.id }]
      ingress: {
        external: true
        transport: 'http'
        targetPort: 8780
        allowInsecure: false
      }
    }
    template: {
      containers: [
        {
          name: 'hub'
          image: hubImage
          env: concat(appSecretEnv, egressEnv)
          resources: { cpu: json('0.5'), memory: '1Gi' }
          volumeMounts: [{ volumeName: 'configuration', mountPath: '/etc/myskills' }]
        }
      ]
      volumes: [configVolume]
      scale: { minReplicas: 1, maxReplicas: 1 } // connexions gardées en mémoire : un seul réplica
    }
  }
  dependsOn: [pullRole, hubRole]
}

output hubFqdn string = deployApps ? hubApp!.properties.configuration.ingress.fqdn : ''
output registryServer string = registry.properties.loginServer
output relayAddress string = relayAddress
output sessionsEnvironment string = sessionsEnv.name
output storageAccount string = storage.name
output hubIdentityClientId string = hubIdentity.properties.clientId
